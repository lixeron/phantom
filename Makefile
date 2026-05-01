.PHONY: dev build clean test doctor ai-service

# Development mode — runs Wails in dev with hot reload
dev:
	wails dev

# Build production binary
build:
	wails build

# Start the Python AI service
ai-service:
	cd ai_service && python main.py

# Install Python dependencies
ai-setup:
	cd ai_service && pip install -r requirements.txt

# Run Go tests
test:
	go test ./...

# Run phantom doctor
doctor:
	go run . doctor

# Clean build artifacts
clean:
	rm -rf build/bin
	rm -rf frontend/dist
	rm -rf frontend/node_modules

# Install Go dependencies
deps:
	go mod tidy
	cd frontend && npm install
