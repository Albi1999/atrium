import { createBrowserRouter, Navigate, RouterProvider } from "react-router-dom";

import { Layout } from "./components/Layout";
import { ChatPage } from "./pages/ChatPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { ReportsPage } from "./pages/ReportsPage";
import { SettingsPage } from "./pages/SettingsPage";

export const routes = [
  {
    element: <Layout />,
    children: [
      { path: "/", element: <Navigate to="/chat" replace /> },
      // One route with an optional segment, so starting a conversation (which adds the
      // session id to the URL) keeps the page mounted while the answer streams.
      { path: "/chat/:sessionId?", element: <ChatPage /> },
      { path: "/reports/:reportId?", element: <ReportsPage /> },
      { path: "/knowledge", element: <KnowledgePage /> },
      { path: "/settings", element: <SettingsPage /> },
    ],
  },
];

const router = createBrowserRouter(routes);

export function App() {
  return <RouterProvider router={router} />;
}
