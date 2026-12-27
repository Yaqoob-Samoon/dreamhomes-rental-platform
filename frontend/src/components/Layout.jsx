import { Suspense } from 'react';
import RouteBoundary from './RouteBoundary';
import Navbar from './Navbar';
import { useSessionRevision } from '../auth/session';
import { Link, Outlet, useLocation } from 'react-router-dom';

const Layout = () => {
  const revision = useSessionRevision();
  const { pathname } = useLocation();
  // Keep in-progress recovery forms mounted when their old socket is revoked.
  const authPage = ['/login', '/register', '/verify-otp', '/forgot-password', '/reset-password'].includes(pathname);
  return (
    <div className="min-h-screen bg-canvas flex flex-col">
      <Navbar key={revision} />
      {/* Outlet wahan render hota hai jahan child routes aate hain */}
      <main className="flex-grow min-w-0 max-w-[1440px] w-full mx-auto px-4 py-6 sm:px-6 lg:px-10 lg:py-8">
        <RouteBoundary key={pathname}>
          <Suspense fallback={<div role="status" className="flex min-h-[45vh] items-center justify-center gap-3 text-sm text-ink-600">
            <span aria-hidden="true" className="h-5 w-5 rounded-full border-2 border-brand-200 border-t-brand-700 animate-spin" />
            Loading page…
          </div>}>
            <Outlet key={authPage ? 'auth' : revision} />
          </Suspense>
        </RouteBoundary>
      </main>
      
      {/* Future mein hum yahan premium Footer add karenge */}
      <footer className="bg-white border-t border-ink-200 py-6 text-center text-ink-600 text-sm mt-auto">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-4 pl-4 pr-24 sm:pl-6 lg:pl-10">
          <span>© {new Date().getFullYear()} DreamHomes</span>
          <Link to="/properties" className="font-medium text-brand-700 hover:underline">Explore properties</Link>
        </div>
      </footer>
    </div>
  );
};

export default Layout;