import { InternationalizationProvider } from "@astryxdesign/core/i18n";
import { LinkProvider } from "@astryxdesign/core/Link";
import zhTW from "@astryxdesign/core/locales/zh-TW.json";
import { Theme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import { QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { Toaster } from "sonner";

import "./index.css";

import { App } from "./App";
import { RouterLink } from "./components/RouterLink";
import { AuthProvider } from "./auth/AuthContext";
import { registerServiceWorker } from "./pwa/registerServiceWorker";
import { createQueryClient } from "./queryClient";

const queryClient = createQueryClient();

registerServiceWorker();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {/* Astryx's built-in strings (必填, 關閉, …) in 繁體中文. */}
    <InternationalizationProvider locale="zh-TW" messages={{ "zh-TW": zhTW }}>
      {/* Light only: the dark theme was dropped (v2 scope). */}
      <Theme theme={neutralTheme} mode="light">
        <QueryClientProvider client={queryClient}>
          <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
            {/* Astryx links (TopNavItem, Link, menu rows with href) navigate client-side. */}
            <LinkProvider component={RouterLink}>
              <AuthProvider>
                <App />
                {/* sonner stays until the PWA update prompt (registerServiceWorker) moves off it. */}
                <Toaster position="top-center" richColors />
              </AuthProvider>
            </LinkProvider>
          </BrowserRouter>
        </QueryClientProvider>
      </Theme>
    </InternationalizationProvider>
  </React.StrictMode>,
);
