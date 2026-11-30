import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AppProvider, useApp } from '@/lib/context';
import Header from '@/components/Header';
import Footer from '@/components/Footer';
import Home from '@/pages/Home';
import HowItWorks from '@/pages/HowItWorks';
import Impact from '@/pages/Impact';
import Login from '@/pages/Login';
import Register from '@/pages/Register';
import DonorDashboard from '@/pages/DonorDashboard';
import NgoDashboard from '@/pages/NgoDashboard';
import AdminDashboard from '@/pages/AdminDashboard';

function Shell() {
  const { user, authLoading } = useApp();

  const protectedRoute = (path: string, el: React.ReactNode, role: string) => {
    if (authLoading) {
      return <p className="p-8 text-center text-sm text-forest-500" role="status">Checking your session...</p>;
    }
    if (!user) return <Navigate to="/login" replace state={{ from: path }} />;
    if (user.role !== role) return <Navigate to={`/${user.role}`} replace />;
    return el;
  };

  return (
    <div className="min-h-screen flex flex-col bg-cream-50">
      <Header />
      <main className="flex-1">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/how-it-works" element={<HowItWorks />} />
          <Route path="/impact" element={<Impact />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/donor" element={protectedRoute('/donor', <DonorDashboard />, 'donor')} />
          <Route path="/ngo" element={protectedRoute('/ngo', <NgoDashboard />, 'ngo')} />
          <Route path="/admin" element={protectedRoute('/admin', <AdminDashboard />, 'admin')} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <Footer />
    </div>
  );
}

export default function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <Shell />
      </BrowserRouter>
    </AppProvider>
  );
}
