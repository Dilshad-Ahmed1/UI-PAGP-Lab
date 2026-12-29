/* API base for the Kaggle/ngrok playground. Override without editing app.js:
   1) Type the URL in the Playground panel (saved to localStorage), or
   2) Create config.local.js that sets window.PIPERAG_CONFIG.apiBaseUrl
*/
window.PIPERAG_CONFIG = Object.assign(
  {
    apiBaseUrl: "",
    requestTimeoutMs: 180000,
    compareTimeoutMs: 720000,
    healthPollMs: 15000,
  },
  window.PIPERAG_CONFIG || {}
);
