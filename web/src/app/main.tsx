import { Success, Failure, Warning, InfoIcon, Loading, X } from "@/components/ui/icons";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { Toaster } from "sonner";
import { Shell } from "@/components/layout/Shell";
import { Agents } from "@/pages/Resources";
import { Contacts } from "@/features/Audience";
import { Campaigns, Campaign, Wizard } from "@/pages/Launch";
import { Telephony, Results, Journal, Call } from "@/pages/Operations";
import "@fontsource-variable/inter";
import "@/styles/index.css";
import "@/styles/voice.css";
import "@/styles/studio.css";
function App() {
  const loc = useLocation();
  return (
    <Shell>
      <Routes key={loc.pathname}>
        {Object.entries({
          campaigns: <Campaigns />,
          "campaigns/new": <Wizard />,
          "campaigns/:id": <Campaign />,
          agents: <Agents />,
          "agents/:id": <Agents />,
          telephony: <Telephony />,
          contacts: <Contacts />,
          "contacts/:listId": <Contacts />,
          results: <Results />,
          calls: <Journal />,
          "calls/:id": <Call />,
        }).map(([path, element]) => (
          <Route key={path} path={"/" + path} element={element} />
        ))}
        <Route path="*" element={<Navigate replace to="/campaigns" />} />
      </Routes>
      <Toaster
        icons={{
          success: <Success size={18}/>,
          error: <Failure size={18}/>,
          warning: <Warning size={18}/>,
          info: <InfoIcon size={18}/>,
          loading: <Loading size={18} className="animate-spin"/>,
          close: <X size={14}/>,
        }}
        toastOptions={{
          style: {
            background: "var(--color-card)",
            color: "var(--color-foreground)",
            borderColor: "var(--border)",
          },
        }}
        position="bottom-right"
      />
    </Shell>
  );
}
createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>,
);
