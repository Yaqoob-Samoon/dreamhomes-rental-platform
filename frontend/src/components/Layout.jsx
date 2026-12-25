import Navbar from './Navbar';
import { useSessionRevision } from '../auth/session';
import { Outlet, useLocation } from 'react-router-dom';

const Layout = () => {
  const revision = useSessionRevision();
  const { pathname } = useLocation();
  // Keep in-progress recovery forms mounted when their old socket is revoked.
  const authPage = ['/login', '/register', '/verify-otp', '/forgot-password', '/reset-password'].includes(pathname);
  return (
    <div className="min-h-screen bg-gray-50 flex flex-col">
      <Navbar key={revision} />
      {/* Outlet wahan render hota hai jahan child routes aate hain */}
      <main className="flex-grow max-w-7xl w-full mx-auto p-4 sm:p-6 lg:p-8 mt-4 transition-all duration-300">
        <Outlet key={authPage ? 'auth' : revision} />
      </main>
      
      {/* Future mein hum yahan premium Footer add karenge */}
      <footer className="bg-white border-t py-6 text-center text-gray-500 text-sm mt-auto">
        © {new Date().getFullYear()} DreamHomes. All rights reserved.
      </footer>
    </div>
  );
};

export default Layout;