import { Navigate, Route, Routes, useLocation } from "react-router";

import { Layout } from "./components/Layout";
import { FinancialsPage } from "./pages/FinancialsPage";
import { HomePage } from "./pages/HomePage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { SupportPage } from "./pages/SupportPage";
import { exactPath, type PagePath } from "./routes";

const ELEMENTS: Record<PagePath, React.ReactNode> = {
  "/home": <HomePage />,
  "/financials": <FinancialsPage />,
  "/support": <SupportPage />,
};

export function App() {
  const exact = exactPath(useLocation().pathname);
  if (exact !== null) return <Navigate to={exact} replace />;
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/home" replace />} />
      <Route element={<Layout />}>
        {Object.entries(ELEMENTS).map(([path, element]) => (
          <Route key={path} path={path} caseSensitive element={element} />
        ))}
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
