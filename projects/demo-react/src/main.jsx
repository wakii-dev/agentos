import React from 'react';
import ReactDOM from 'react-dom/client';

function App() {
  return (
    <div style={{ padding: '40px', fontFamily: 'sans-serif', background: '#0a1220', color: '#fff', minHeight: '100vh' }}>
      <h1>Demo React Project (AgentOS Workspace)</h1>
      <p>This project is managed and monitored live inside AgentOS.</p>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById('root')).render(<App />);
