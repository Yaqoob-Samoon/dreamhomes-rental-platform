import { lazy } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import Layout from './components/Layout';
import Home from './pages/Home';
import ProtectedRoute from './components/ProtectedRoute';
import AIChatbotWidget from './components/AIChatbotWidget';

const Login = lazy(() => import('./pages/Login'));
const Register = lazy(() => import('./pages/Register'));
const CreateProperty = lazy(() => import('./pages/CreateProperty'));
const PropertyDetails = lazy(() => import('./pages/PropertyDetails'));
const Dashboard = lazy(() => import('./pages/Dashboard'));
const EditProperty = lazy(() => import('./pages/EditProperty'));
const Favorites = lazy(() => import('./pages/Favorites'));
const AdminDashboard = lazy(() => import('./pages/AdminDashboard'));
const Messages = lazy(() => import('./pages/Messages'));
const Properties = lazy(() => import('./pages/Properties'));
const VerifyEmail = lazy(() => import('./pages/VerifyEmail'));
const ForgotPassword = lazy(() => import('./pages/ForgotPassword'));
const ResetPassword = lazy(() => import('./pages/ResetPassword'));
const VerifyOTP = lazy(() => import('./pages/VerifyOTP'));

function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Layout Wrapper Route */}
        <Route element={<Layout />}>
          {/* Public / Standard Routes */}
          <Route path="/" element={<Home />} />
          <Route path="/properties" element={<Properties />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/property/:id" element={<PropertyDetails />} />
          <Route path="/dashboard" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
          <Route path="/edit-property/:id" element={<ProtectedRoute allowedRoles={['LANDLORD']}><EditProperty /></ProtectedRoute>} />
          <Route path="/favorites" element={<ProtectedRoute><Favorites /></ProtectedRoute>} />
          <Route path="/admin" element={<ProtectedRoute allowedRoles={['ADMIN']}><AdminDashboard /></ProtectedRoute>} />
          <Route path="/verify-email" element={<VerifyEmail />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/reset-password" element={<ResetPassword />} />
          <Route path="/verify-otp" element={<VerifyOTP />} />
          
          {/* Protected Routes */}
          <Route 
            path="/chat" 
            element={
              <ProtectedRoute>
                <Messages />
              </ProtectedRoute>
            } 
          />
          <Route 
            path="/create-property" 
            element={
              <ProtectedRoute allowedRoles={['LANDLORD']}>
                <CreateProperty />
              </ProtectedRoute>
            } 
          />
        </Route>
      </Routes>

      {/* ✅ Floating AI Chatbot Widget */}
      <AIChatbotWidget />
      
    </BrowserRouter>
  );
}

export default App;