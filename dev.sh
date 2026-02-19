#!/bin/bash

# Development Script for Telegram Signal Copier
# Runs both backend and frontend with auto-reload and unified logging

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
MAGENTA='\033[0;35m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Configuration
LOG_DIR="logs"
BACKEND_LOG="$LOG_DIR/backend.log"
FRONTEND_LOG="$LOG_DIR/frontend.log"
ERROR_LOG="$LOG_DIR/errors.log"
COMBINED_LOG="$LOG_DIR/combined.log"
BACKEND_PORT=8000
FRONTEND_PORT=5173

# PID files
BACKEND_PID=""
FRONTEND_PID=""
TAIL_BACKEND_PID=""
TAIL_FRONTEND_PID=""
TAIL_COMBINED_PID=""
HEALTH_MONITOR_PID=""

# Runtime options
SHOW_ERRORS_ONLY=false
VERBOSE=false
HEALTH_CHECK=true

# Cleanup guard
CLEANED_UP=false

# Parse command line arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --errors-only)
            SHOW_ERRORS_ONLY=true
            shift
            ;;
        --verbose)
            VERBOSE=true
            shift
            ;;
        --no-health-check)
            HEALTH_CHECK=false
            shift
            ;;
        --backend-port)
            BACKEND_PORT="$2"
            shift 2
            ;;
        --frontend-port)
            FRONTEND_PORT="$2"
            shift 2
            ;;
        --help)
            echo "Usage: $0 [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --errors-only         Only show errors and warnings in logs"
            echo "  --verbose             Show backend debug logs"
            echo "  --no-health-check     Disable automatic health checks"
            echo "  --backend-port PORT   Backend port (default: 8000)"
            echo "  --frontend-port PORT  Frontend port (default: 5173)"
            echo "  --help                Show this help message"
            echo ""
            echo "Examples:"
            echo "  $0"
            echo "  $0 --errors-only"
            echo "  $0 --verbose"
            echo "  $0 --backend-port 8010 --frontend-port 5174"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

# Cleanup function
cleanup() {
    if [ "$CLEANED_UP" = true ]; then
        return
    fi
    CLEANED_UP=true

    echo ""
    echo -e "${YELLOW}Shutting down development servers...${NC}"

    # Kill health monitor and combined tail
    [ -n "$HEALTH_MONITOR_PID" ] && kill $HEALTH_MONITOR_PID 2>/dev/null || true
    [ -n "$TAIL_COMBINED_PID" ] && kill $TAIL_COMBINED_PID 2>/dev/null || true
    
    # Kill backend
    if [ -n "$BACKEND_PID" ]; then
        echo -e "${BLUE}[BACKEND]${NC} Stopping (PID: $BACKEND_PID)..."
        kill $BACKEND_PID 2>/dev/null || true
    fi
    
    # Kill frontend
    if [ -n "$FRONTEND_PID" ]; then
        echo -e "${CYAN}[FRONTEND]${NC} Stopping (PID: $FRONTEND_PID)..."
        kill $FRONTEND_PID 2>/dev/null || true
    fi
    
    # Kill log tails
    [ -n "$TAIL_BACKEND_PID" ] && kill $TAIL_BACKEND_PID 2>/dev/null || true
    [ -n "$TAIL_FRONTEND_PID" ] && kill $TAIL_FRONTEND_PID 2>/dev/null || true
    
    # Kill any remaining processes
    pkill -f "uvicorn backend.main:app" 2>/dev/null || true
    pkill -f "vite.*$FRONTEND_PORT" 2>/dev/null || true
    
    echo -e "${GREEN}✅ Cleanup complete${NC}"
    exit 0
}

# Trap Ctrl+C and other signals
trap cleanup SIGINT SIGTERM EXIT

# Print header
print_header() {
    echo ""
    echo "════════════════════════════════════════════════════════════════════════════════"
    echo -e "              ${GREEN}🚀 TELEGRAM SIGNAL COPIER - DEV MODE 🚀${NC}"
    echo "════════════════════════════════════════════════════════════════════════════════"
    echo -e "Mode: ${MAGENTA}$([ "$SHOW_ERRORS_ONLY" = true ] && echo "ERRORS ONLY" || echo "FULL LOGS")${NC}"
    echo -e "Verbose: ${MAGENTA}$([ "$VERBOSE" = true ] && echo "ON" || echo "OFF")${NC}"
    echo -e "Health Check: ${MAGENTA}$([ "$HEALTH_CHECK" = true ] && echo "ENABLED" || echo "DISABLED")${NC}"
    echo ""
}

# Check dependencies
check_dependencies() {
    echo -e "${YELLOW}Checking dependencies...${NC}"
    
    # Check Python
    if ! command -v python3 &> /dev/null; then
        echo -e "${RED}❌ Python 3 not found!${NC}"
        exit 1
    fi
    echo -e "${GREEN}✅ Python 3:${NC} $(python3 --version)"
    
    # Check Node.js
    if ! command -v node &> /dev/null; then
        echo -e "${RED}❌ Node.js not found!${NC}"
        exit 1
    fi
    echo -e "${GREEN}✅ Node.js:${NC} $(node --version)"
    
    # Check npm
    if ! command -v npm &> /dev/null; then
        echo -e "${RED}❌ npm not found!${NC}"
        exit 1
    fi
    echo -e "${GREEN}✅ npm:${NC} $(npm --version)"
    
    # Check if backend venv exists
    if [ ! -d ".venv" ]; then
        echo -e "${YELLOW}⚠️  Python virtual environment not found${NC}"
        echo -e "${YELLOW}Creating virtual environment...${NC}"
        python3 -m venv .venv
        source .venv/bin/activate
        pip install -r backend/requirements.txt
        echo -e "${GREEN}✅ Virtual environment created${NC}"
    fi
    
    # Check if node_modules exists
    if [ ! -d "frontend/node_modules" ]; then
        echo -e "${YELLOW}⚠️  Node modules not found${NC}"
        echo -e "${YELLOW}Installing dependencies...${NC}"
        cd frontend
        npm install
        cd ..
        echo -e "${GREEN}✅ Node modules installed${NC}"
    fi
    
    echo ""
}

# Create log directory
create_log_dir() {
    mkdir -p "$LOG_DIR"
    
    # Clear old logs
    > "$BACKEND_LOG"
    > "$FRONTEND_LOG"
    > "$ERROR_LOG"
    > "$COMBINED_LOG"
}

# Kill processes on a port
kill_port_processes() {
    local port=$1
    # Check for both IPv4 and IPv6
    local pids=$(lsof -t -i:$port)
    if [ -n "$pids" ]; then
        echo -e "${YELLOW}Port $port is in use. Killing processes...${NC}"
        # Show details of what's being killed
        lsof -i :$port
        
        # Kill the processes
        for pid in $pids; do
            echo -e "${RED}Killing PID $pid...${NC}"
            kill -9 $pid 2>/dev/null || true
        done
        
        # Give OS a moment to release the port
        sleep 1
    fi
}

# Start backend
start_backend() {
    echo -e "${BLUE}[BACKEND]${NC} Starting on http://localhost:${BACKEND_PORT}..."
    
    # Activate venv and start uvicorn
    source .venv/bin/activate
    
    # Run from root so 'backend.main:app' resolution works correctly
    # We set PYTHONPATH to include current directory just in case
    export PYTHONPATH=$PYTHONPATH:.
    
    uvicorn backend.main:app \
        --reload \
        --host 0.0.0.0 \
        --port $BACKEND_PORT \
        --log-level $([ "$VERBOSE" = true ] && echo "debug" || echo "info") \
        > "$BACKEND_LOG" 2>&1 &
    
    BACKEND_PID=$!
    
    echo -e "${BLUE}[BACKEND]${NC} PID: $BACKEND_PID"
    echo -e "${BLUE}[BACKEND]${NC} Logs: $BACKEND_LOG"
    echo ""
}

# Highlight and route errors into ERROR_LOG for quick triage
process_log_line() {
    local line="$1"
    local source="$2"
    [ -z "$line" ] && return

    if [ "$SHOW_ERRORS_ONLY" = true ]; then
        if ! echo "$line" | grep -qiE "error|exception|failed|warning|critical|traceback"; then
            return
        fi
    fi

    local prefix=""
    local colored_line="$line"
    if [ "$source" = "backend" ]; then
        prefix="${BLUE}[BACKEND]${NC}"
    else
        prefix="${CYAN}[FRONTEND]${NC}"
    fi

    if echo "$line" | grep -qiE "error|exception|failed|critical|traceback"; then
        colored_line="${RED}${line}${NC}"
        echo "[$source] $line" >> "$ERROR_LOG"
    elif echo "$line" | grep -qiE "warning"; then
        colored_line="${YELLOW}${line}${NC}"
        echo "[$source] $line" >> "$ERROR_LOG"
    elif echo "$line" | grep -qiE "success|completed|started|connected|ready"; then
        colored_line="${GREEN}${line}${NC}"
    fi

    echo -e "$prefix $colored_line"
}

# Health monitor for backend availability and process liveness
health_monitor() {
    while true; do
        sleep 30

        if ! curl -s -f "http://localhost:${BACKEND_PORT}/health" > /dev/null 2>&1; then
            local msg="[HEALTH] Backend health check failed at $(date '+%Y-%m-%d %H:%M:%S')"
            echo -e "${RED}${msg}${NC}"
            echo "$msg" >> "$ERROR_LOG"
        fi

        if ! kill -0 $BACKEND_PID 2>/dev/null; then
            local bmsg="[HEALTH] Backend process died (PID: $BACKEND_PID)"
            echo -e "${RED}${bmsg}${NC}"
            echo "$bmsg" >> "$ERROR_LOG"
        fi

        if ! kill -0 $FRONTEND_PID 2>/dev/null; then
            local fmsg="[HEALTH] Frontend process died (PID: $FRONTEND_PID)"
            echo -e "${RED}${fmsg}${NC}"
            echo "$fmsg" >> "$ERROR_LOG"
        fi
    done
}

# Start frontend
start_frontend() {
    echo -e "${CYAN}[FRONTEND]${NC} Starting on http://localhost:${FRONTEND_PORT}..."
    
    cd frontend
    npm run dev -- --port $FRONTEND_PORT --host 0.0.0.0 \
        > "../$FRONTEND_LOG" 2>&1 &
    
    FRONTEND_PID=$!
    cd ..
    
    echo -e "${CYAN}[FRONTEND]${NC} PID: $FRONTEND_PID"
    echo -e "${CYAN}[FRONTEND]${NC} Logs: $FRONTEND_LOG"
    echo ""
}

# Monitor logs
monitor_logs() {
    echo -e "${GREEN}Monitoring logs (Ctrl+C to stop)...${NC}"
    echo "════════════════════════════════════════════════════════════════════════════════"
    echo ""
    
    # Wait a bit for servers to start
    sleep 2
    
    # Tail backend logs with highlighting
    tail -f "$BACKEND_LOG" 2>/dev/null | while IFS= read -r line; do
        process_log_line "$line" "backend"
    done &
    TAIL_BACKEND_PID=$!
    
    # Tail frontend logs with highlighting
    tail -f "$FRONTEND_LOG" 2>/dev/null | while IFS= read -r line; do
        process_log_line "$line" "frontend"
    done &
    TAIL_FRONTEND_PID=$!
    
    # Also write to combined log
    tail -f "$BACKEND_LOG" "$FRONTEND_LOG" > "$COMBINED_LOG" 2>&1 &
    TAIL_COMBINED_PID=$!

    # Start health monitor if enabled
    if [ "$HEALTH_CHECK" = true ]; then
        health_monitor &
        HEALTH_MONITOR_PID=$!
    fi
    
    # Wait indefinitely (until Ctrl+C)
    wait
}

# Print URLs
print_urls() {
    echo ""
    echo "════════════════════════════════════════════════════════════════════════════════"
    echo -e "${GREEN}🎉 Development servers are running!${NC}"
    echo "════════════════════════════════════════════════════════════════════════════════"
    echo ""
    echo -e "${BLUE}Backend:${NC}   http://localhost:${BACKEND_PORT}"
    echo -e "           http://localhost:${BACKEND_PORT}/docs (API Documentation)"
    echo ""
    echo -e "${CYAN}Frontend:${NC}  http://localhost:${FRONTEND_PORT}"
    echo ""
    echo -e "${MAGENTA}Logs:${NC}"
    echo "  • Backend:  $BACKEND_LOG"
    echo "  • Frontend: $FRONTEND_LOG"
    echo "  • Errors:   $ERROR_LOG"
    echo "  • Combined: $COMBINED_LOG"
    echo ""
    echo -e "${YELLOW}Features:${NC}"
    echo "  • Auto-reload on code changes (both backend and frontend)"
    echo "  • Unified log output with color-coded prefixes"
    echo "  • Error and warning surfacing in $ERROR_LOG"
    echo "  • Health monitoring with /health checks every 30s"
    echo "  • Press Ctrl+C to stop all servers"
    echo "  • Run with --errors-only for focused triage"
    echo ""
    echo "════════════════════════════════════════════════════════════════════════════════"
    echo ""
}

# Main execution
main() {
    # Be authoritative: kill anything blocking our ports
    echo -e "${YELLOW}Ensuring ports are clear...${NC}"
    kill_port_processes $BACKEND_PORT
    kill_port_processes $FRONTEND_PORT
    
    # Also kill by name just in case they are on different ports or hanging
    pkill -f "uvicorn backend.main:app" 2>/dev/null || true
    pkill -f "vite.*$FRONTEND_PORT" 2>/dev/null || true
    
    print_header
    check_dependencies
    create_log_dir
    start_backend
    start_frontend
    print_urls
    
    # Give servers time to start
    sleep 3
    
    # Check if servers are running
    if ! kill -0 $BACKEND_PID 2>/dev/null; then
        echo -e "${RED}❌ Backend failed to start! Check $BACKEND_LOG${NC}"
        tail -n 80 "$BACKEND_LOG"
        exit 1
    fi
    
    if ! kill -0 $FRONTEND_PID 2>/dev/null; then
        echo -e "${RED}❌ Frontend failed to start! Check $FRONTEND_LOG${NC}"
        tail -n 80 "$FRONTEND_LOG"
        exit 1
    fi

    # Verify backend endpoint is responding for faster failure surfacing
    if ! curl -s -f "http://localhost:${BACKEND_PORT}/health" > /dev/null 2>&1; then
        echo -e "${YELLOW}⚠️  Backend process is up but /health is not ready yet. Check $BACKEND_LOG${NC}"
        echo "[startup] Backend process running but /health not ready" >> "$ERROR_LOG"
    fi
    
    # Start log monitoring
    monitor_logs
}

# Run main
main
