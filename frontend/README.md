# cTrader Async - Signal Copier Frontend

Modern React frontend for the cTrader Async Telegram Signal Copier system. This interface provides real-time monitoring and management of Telegram signal channels, broker accounts, and automated trading execution.

## 🚀 Features

- **Real-time Signal Monitoring** - Live WebSocket updates for signals and trades
- **Telegram Session Management** - In-browser phone verification flow
- **Multi-Account Support** - Manage multiple Telegram accounts and broker connections
- **Live Dashboard** - Real-time stats, P&L tracking, and performance metrics
- **Signal Analysis** - AI-powered signal parsing with confidence scores
- **Trade Management** - Monitor open positions, execute manual trades, close positions
- **Channel Management** - Subscribe to signal channels, configure filters and routing
- **Broker Integration** - cTrader, MT4/MT5 support via backend API

## 🏗️ Architecture

### Technology Stack
- **React 18** - Modern UI framework
- **TypeScript** - Type-safe development
- **Tailwind CSS** - Utility-first styling
- **Vite** - Fast build tool and dev server
- **WebSocket** - Real-time bidirectional communication

### Key Components

#### Services Layer
- **`api.ts`** - REST API client for backend communication
- **`websocket.ts`** - WebSocket client for real-time updates
- **`hooks/useWebSocket.ts`** - React hook for WebSocket subscriptions
- **`hooks/useApi.ts`** - React hook for API calls with loading states

#### Context Providers
- **`TelegramContext`** - Global Telegram session state management

#### Core Components
- **`Dashboard`** - Overview stats, recent signals, account performance
- **`SignalsView`** - Signal feed with filtering and live updates
- **`ChannelsView`** - Telegram channel management
- **`BrokerView`** - Broker account configuration
- **`SettingsView`** - Telegram session setup and app configuration
- **`TelegramSessionModal`** - Phone verification flow

## 📦 Installation

```bash
cd backend
npm install
```

## ⚙️ Configuration

Create a `.env` file based on `.env.example`:

```bash
cp .env.example .env
```

Configure backend endpoints:

```env
VITE_API_BASE_URL=http://localhost:8000
VITE_WS_BASE_URL=ws://localhost:8000
```

For production:
```env
VITE_API_BASE_URL=https://api.yourdomain.com
VITE_WS_BASE_URL=wss://api.yourdomain.com
```

## 🚀 Development

Start the development server:

```bash
npm run dev
```

The app will be available at `http://localhost:5173`

## 🏭 Production Build

Build for production:

```bash
npm run build
```

Preview production build:

```bash
npm run preview
```

## 🔌 Backend Integration

This frontend is designed to work with the cTrader Async backend (FastAPI). The backend must implement the following endpoints:

### REST API Endpoints

#### Authentication
- `POST /auth/login` - JWT authentication

#### Telegram Session
- `POST /telegram/session/start` - Start session with phone number
- `POST /telegram/session/verify` - Verify OTP code
- `GET /telegram/status` - Get current session status

#### Accounts
- `GET /accounts` - List all Telegram accounts
- `POST /accounts` - Create new account
- `DELETE /accounts/{id}` - Remove account

#### Channels
- `GET /channels` - List subscribed channels
- `POST /channels` - Add new channel
- `PATCH /channels/{id}` - Update channel settings
- `DELETE /channels/{id}` - Remove channel

#### Signals
- `GET /signals` - Get signals with filtering (status, channel, limit)
- `POST /signals/{id}/execute` - Manually execute a signal

#### Trades
- `GET /trades` - Get trades with filtering (status, limit)
- `POST /trades/{id}/close` - Close a trade (full or partial)

#### Dashboard
- `GET /dashboard/stats` - Get aggregated statistics

#### Routing
- `GET /routing` - Get channel→account routing rules
- `POST /routing` - Create routing rule
- `DELETE /routing/{id}` - Delete routing rule

### WebSocket Events

The frontend subscribes to the following WebSocket events:

- `signal_received` - New signal received from Telegram
- `signal_parsed` - Signal parsed with AI/regex
- `trade_opened` - New trade executed
- `trade_closed` - Trade closed (TP/SL hit or manual)
- `trade_modified` - Trade SL/TP modified
- `account_update` - Account balance/equity updated
- `error` - Error occurred
- `connection_status` - WebSocket connection status change

## 📁 Project Structure

```
backend/
├── src/
│   ├── components/          # React components
│   │   ├── Dashboard.tsx
│   │   ├── SignalsView.tsx
│   │   ├── SignalCard.tsx
│   │   ├── ChannelsView.tsx
│   │   ├── BrokerView.tsx
│   │   ├── AccountsView.tsx
│   │   ├── AddAccountWizard.tsx
│   │   ├── LogsView.tsx
│   │   ├── SettingsView.tsx
│   │   ├── TelegramSessionModal.tsx
│   │   └── Sidebar.tsx
│   ├── contexts/            # React contexts
│   │   └── TelegramContext.tsx
│   ├── hooks/               # Custom React hooks
│   │   ├── useWebSocket.ts
│   │   └── useApi.ts
│   ├── services/            # API and WebSocket clients
│   │   ├── api.ts
│   │   └── websocket.ts
│   ├── types/               # TypeScript definitions
│   │   └── index.ts
│   ├── utils/               # Utility functions
│   │   └── cn.ts
│   ├── App.tsx              # Main app component
│   ├── main.tsx             # App entry point
│   └── index.css            # Global styles
├── .env.example             # Environment variables template
├── package.json
├── tsconfig.json
├── vite.config.ts
└── README.md
```

## 🔧 Key Implementation Details

### WebSocket Connection
The WebSocket client automatically:
- Connects on app mount
- Reconnects on disconnect (up to 10 attempts)
- Includes JWT token for authentication
- Emits connection status events

### Real-time Updates
Components subscribe to specific events:

```typescript
const { subscribe } = useWebSocket();

useEffect(() => {
  const unsubscribe = subscribe(WebSocketEventType.SIGNAL_RECEIVED, (message) => {
    // Handle new signal
  });
  
  return () => unsubscribe();
}, []);
```

### API Calls with Loading States

```typescript
const { data, loading, error, execute } = useApi();

const fetchData = () => {
  execute(() => apiClient.getSignals());
};
```

### Telegram Session Flow
1. User enters phone, API ID, API Hash
2. Backend sends OTP via Telegram
3. User enters verification code
4. Session established and stored

## 🎨 UI/UX Features

- **Dark Theme** - Modern dark UI optimized for trading
- **Responsive Design** - Mobile, tablet, desktop support
- **Real-time Indicators** - Live connection status, active trades
- **Empty States** - Helpful guidance when no data available
- **Loading States** - Clear feedback during data fetching
- **Error Handling** - User-friendly error messages

## 🔐 Security Notes

- JWT tokens stored in localStorage
- API keys entered in-browser, sent to backend over HTTPS
- WebSocket authenticated with token parameter
- No sensitive data persisted in frontend

## 📊 State Management

- **Local State** - React useState for component-specific state
- **Context API** - Global Telegram session state
- **API Cache** - Minimal caching, relies on backend as source of truth
- **WebSocket** - Real-time state synchronization

## 🚦 Development Guidelines

1. **API Integration** - All data fetching through `apiClient`
2. **Real-time Updates** - Use `useWebSocket` hook for subscriptions
3. **Type Safety** - Define interfaces for all API responses
4. **Error Handling** - Always handle API errors gracefully
5. **Loading States** - Show loading indicators for async operations
6. **Empty States** - Provide helpful messages when no data

## 🧪 Testing Backend Integration

The frontend expects the backend to be running at the configured API URL. To test:

1. Start backend server
2. Configure `.env` with correct URLs
3. Start frontend dev server
4. Check browser console for connection status
5. Use browser DevTools Network tab to debug API calls

## 📝 TODO

Backend features required for full functionality:
- [ ] Implement all REST API endpoints
- [ ] Implement WebSocket server with event broadcasting
- [ ] Add JWT authentication
- [ ] Telegram session management (Telethon integration)
- [ ] Signal parsing service (Gemini AI + regex)
- [ ] cTrader executor (ctc library)
- [ ] Trade lifecycle management
- [ ] Database persistence (SQLAlchemy async)

## 📄 License

This project is part of the cTrader Async Signal Copier system.

## 🤝 Contributing

1. Follow TypeScript best practices
2. Maintain consistent component structure
3. Update types when adding new API endpoints
4. Test WebSocket integrations thoroughly
5. Document complex logic
