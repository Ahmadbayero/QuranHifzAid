import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { AuthProvider } from "./hooks/useAuth";
import { applyTheme, getStoredTheme } from "./hooks/useTheme";
import { locale, isRTL } from "./lib/i18n";
import "./index.css";

applyTheme(getStoredTheme());

document.documentElement.lang = locale;
document.documentElement.dir = isRTL ? "rtl" : "ltr";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <AuthProvider>
      <App />
    </AuthProvider>
  </React.StrictMode>,
);
