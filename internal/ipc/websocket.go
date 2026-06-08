package ipc

import (
	"encoding/json"
	"fmt"
	"log"
	"net/http"
	"sync"

	"github.com/gorilla/websocket"
)

// MessageType identifies what kind of IPC message is being sent
type MessageType string

const (
	MsgPing              MessageType = "ping"
	MsgPong              MessageType = "pong"
	MsgInitConfig        MessageType = "init.config"
	MsgTranscriptSegment MessageType = "transcript.segment"
	MsgScreenFrame       MessageType = "screen.frame"
	MsgSuggestionRequest MessageType = "suggestion.request"
	MsgSuggestionResult  MessageType = "suggestion.result"
	MsgModeChange        MessageType = "mode.change"
	MsgProfileSwitch     MessageType = "profile.switch"
	MsgBriefingLoad      MessageType = "briefing.load"
	MsgStatus            MessageType = "status"
	MsgError             MessageType = "error"

	// Interview flow
	MsgInterviewStart     MessageType = "interview.start"
	MsgInterviewQuestions MessageType = "interview.questions"
	MsgInterviewSubmit    MessageType = "interview.submit"
	MsgInterviewResult    MessageType = "interview.result"
)

// Message is the envelope for all IPC communication
type Message struct {
	Type    MessageType     `json:"type"`
	Payload json.RawMessage `json:"payload"`
}

// Hub manages the WebSocket connection between Go engine and Python AI service
type Hub struct {
	mu           sync.RWMutex
	conn         *websocket.Conn
	addr         string
	handlers     map[MessageType]HandlerFunc
	onConnect    func()
	onDisconnect func()
}

// HandlerFunc processes an incoming IPC message
type HandlerFunc func(payload json.RawMessage)

var upgrader = websocket.Upgrader{
	CheckOrigin: func(r *http.Request) bool {
		// Accept all localhost connections
		return true
	},
}

// NewHub creates a new IPC hub that listens on the given address
func NewHub(host string, port int) *Hub {
	return &Hub{
		addr:     fmt.Sprintf("%s:%d", host, port),
		handlers: make(map[MessageType]HandlerFunc),
	}
}

// OnConnect sets a callback for when the Python service connects
func (h *Hub) OnConnect(fn func()) {
	h.onConnect = fn
}

// OnDisconnect sets a callback for when the Python service disconnects
func (h *Hub) OnDisconnect(fn func()) {
	h.onDisconnect = fn
}

// Handle registers a handler for a specific message type
func (h *Hub) Handle(msgType MessageType, handler HandlerFunc) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.handlers[msgType] = handler
}

// Send sends a message to the connected Python service
func (h *Hub) Send(msgType MessageType, payload interface{}) error {
	h.mu.RLock()
	conn := h.conn
	h.mu.RUnlock()

	if conn == nil {
		return fmt.Errorf("no active connection to AI service")
	}

	data, err := json.Marshal(payload)
	if err != nil {
		return fmt.Errorf("failed to marshal payload: %w", err)
	}

	msg := Message{
		Type:    msgType,
		Payload: json.RawMessage(data),
	}

	msgBytes, err := json.Marshal(msg)
	if err != nil {
		return fmt.Errorf("failed to marshal message: %w", err)
	}

	h.mu.Lock()
	defer h.mu.Unlock()
	return conn.WriteMessage(websocket.TextMessage, msgBytes)
}

// Start begins listening for WebSocket connections from the Python AI service
func (h *Hub) Start() error {
	mux := http.NewServeMux()
	mux.HandleFunc("/ws", h.handleConnection)

	log.Printf("[IPC] WebSocket server starting on %s", h.addr)
	return http.ListenAndServe(h.addr, mux)
}

// IsConnected returns whether the Python AI service is currently connected
func (h *Hub) IsConnected() bool {
	h.mu.RLock()
	defer h.mu.RUnlock()
	return h.conn != nil
}

func (h *Hub) handleConnection(w http.ResponseWriter, r *http.Request) {
	conn, err := upgrader.Upgrade(w, r, nil)
	if err != nil {
		log.Printf("[IPC] Upgrade error: %v", err)
		return
	}

	h.mu.Lock()
	if h.conn != nil {
		h.conn.Close()
	}
	h.conn = conn
	h.mu.Unlock()

	log.Println("[IPC] AI service connected")
	if h.onConnect != nil {
		h.onConnect()
	}

	defer func() {
		h.mu.Lock()
		h.conn = nil
		h.mu.Unlock()
		conn.Close()
		log.Println("[IPC] AI service disconnected")
		if h.onDisconnect != nil {
			h.onDisconnect()
		}
	}()

	for {
		_, msgBytes, err := conn.ReadMessage()
		if err != nil {
			if websocket.IsUnexpectedCloseError(err, websocket.CloseGoingAway, websocket.CloseNormalClosure) {
				log.Printf("[IPC] Read error: %v", err)
			}
			break
		}

		var msg Message
		if err := json.Unmarshal(msgBytes, &msg); err != nil {
			log.Printf("[IPC] Invalid message format: %v", err)
			continue
		}

		if msg.Type == MsgPing {
			h.Send(MsgPong, map[string]string{"status": "ok"})
			continue
		}

		h.mu.RLock()
		handler, ok := h.handlers[msg.Type]
		h.mu.RUnlock()

		if ok {
			go handler(msg.Payload)
		} else {
			log.Printf("[IPC] No handler for message type: %s", msg.Type)
		}
	}
}
