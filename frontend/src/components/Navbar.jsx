import { useState, useEffect, useRef } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";
import {
  Home,
  Search,
  MessageSquare,
  LayoutDashboard,
  LogOut,
  Menu,
  X,
  Bell,
  CheckCircle2,
  Heart,
  ShieldAlert // ✅ Added ShieldAlert for Admin Icon
} from "lucide-react";
import { jwtDecode } from "jwt-decode";
import { clearSession } from "../auth/session";
import api, { WS_URL } from "../api";

import { mergeNotifications, notificationPath } from "../workflows";

const Navbar = () => {
  const [isOpen, setIsOpen] = useState(false);
  const [showNotifDropdown, setShowNotifDropdown] = useState(false);
  const [notifications, setNotifications] = useState([]);
  const unreadCount = notifications.filter(n => !n.is_read).length;
  const [inboxError, setInboxError] = useState('');
  const [syncing, setSyncing] = useState(true);
  const syncInbox = useRef(null);
  const opening = useRef(false);
  const notifRef = useRef(null);

  const navigate = useNavigate();
  const location = useLocation();
  const token = localStorage.getItem("token");

  // ✅ Extract role from token
  let role = null;
  if (token) {
    try {
      const decoded = jwtDecode(token);
      role = decoded.role;
    } catch {
      console.error("Invalid token");
    }
  }

  useEffect(() => {
    if (!token) return;
    let active = true;
    let socket, timer;
    let delay = 1000;
    const sync = async () => {
      try {
        const { data } = await api.get('/notifications/');
        if (active) {
          setNotifications(current => mergeNotifications(current, data));
          setInboxError('');
        }
      } catch {
        if (active) setInboxError('Could not refresh notifications.');
      } finally {
        if (active) setSyncing(false);
      }
    };
    syncInbox.current = sync;
    const connect = () => {
      if (!active || localStorage.getItem('token') !== token) return;
      socket = new WebSocket(`${WS_URL}/api/chat/ws?token=${encodeURIComponent(token)}`);
      socket.onopen = () => {
        delay = 1000;
        if (active) sync();
      };
      socket.onmessage = event => {
        if (!active) return;
        try {
          const data = JSON.parse(event.data);
          if (data.type === 'new_notification') {
            setNotifications(current => mergeNotifications(current, [data.notification]));
          }
        } catch { /* Ignore malformed frames. */ }
      };
      socket.onclose = event => {
        if (!active) return;
        if (event.code === 1008) {
          clearSession(token);
          return;
        }
        timer = setTimeout(connect, delay);
        delay = Math.min(delay * 2, 30000);
      };
    };
    sync();
    connect();
    return () => {
      active = false;
      syncInbox.current = null;
      clearTimeout(timer);
      socket?.close();
    };
  }, [token]);

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (notifRef.current && !notifRef.current.contains(event.target)) {
        setShowNotifDropdown(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const handleLogout = () => {
    clearSession(token);
    navigate("/login");
  };

  const handleNotificationClick = async (notif) => {
    if (opening.current) return;
    opening.current = true;
    try {
      if (!notif.is_read) {
        await api.put(`/notifications/${notif.id}/read`);
        setNotifications(current => mergeNotifications(current, [{ ...notif, is_read: true }]));
      }
    } catch {
      setInboxError('Could not mark this notification as read.');
    } finally {
      opening.current = false;
    }
    if (localStorage.getItem('token') !== token) return;
    setShowNotifDropdown(false);
    setIsOpen(false);
    navigate(notificationPath(notif, role));
  };

  const navItems = [
    { path: '/properties', label: 'Explore', icon: Search },
    ...(token ? [
      role === 'ADMIN' ? { path: '/admin', label: 'Admin', icon: ShieldAlert }
        : { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { path: '/favorites', label: 'Saved', icon: Heart },
      { path: '/chat', label: 'Messages', icon: MessageSquare },
    ] : []),
  ];
  const closeMenus = () => { setIsOpen(false); setShowNotifDropdown(false); };

  useEffect(() => {
    const closeOnEscape = event => {
      if (event.key === 'Escape') { setIsOpen(false); setShowNotifDropdown(false); }
    };
    document.addEventListener('keydown', closeOnEscape);
    return () => document.removeEventListener('keydown', closeOnEscape);
  }, []);

  const navClass = path => `flex min-h-10 items-center gap-2 rounded-lg px-3 text-sm font-semibold transition-colors ${location.pathname === path
    ? 'bg-brand-50 text-brand-800' : 'text-ink-600 hover:bg-ink-50 hover:text-brand-800'}`;

  return (
    <nav aria-label="Main navigation" className="sticky top-0 z-50 border-b border-ink-200 bg-white/95 backdrop-blur-md">
      <div className="mx-auto flex h-[72px] max-w-[1440px] items-center gap-2 px-4 sm:px-6 lg:px-10">
        <Link to="/" onClick={closeMenus} className="flex shrink-0 items-center gap-2.5">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-900 text-white">
            <Home className="h-5 w-5" strokeWidth={2} aria-hidden="true" />
          </span>
          <span className="text-xl font-bold tracking-[-.045em] text-brand-950">Dream<span className="text-brand-700">Homes</span></span>
        </Link>

        <div className="ml-auto hidden items-center gap-1 lg:flex">
          {navItems.map(({ path, label, icon: Icon }) => (
            <Link key={path} to={path} onClick={closeMenus} aria-current={location.pathname === path ? 'page' : undefined} className={navClass(path)}>
              <Icon aria-hidden="true" className="h-4 w-4" /> {label}
            </Link>
          ))}
          {token ? (
            <button type="button" onClick={handleLogout} className="flex min-h-10 items-center gap-2 rounded-lg px-3 text-sm font-semibold text-ink-600 hover:bg-red-50 hover:text-red-700">
              <LogOut aria-hidden="true" className="h-4 w-4" /> Logout
            </button>
          ) : (
            <>
              <Link to="/login" className={navClass('/login')}>Log in</Link>
              <Link to="/register" className="dh-primary ml-2">Sign up</Link>
            </>
          )}
        </div>

        {token && (
          <div className="relative ml-auto lg:ml-1" ref={notifRef}>
            <button type="button" aria-expanded={showNotifDropdown}
              aria-label={unreadCount ? `Notifications, ${unreadCount} unread` : 'Notifications'}
              onClick={() => {
                if (!showNotifDropdown) syncInbox.current?.();
                setShowNotifDropdown(!showNotifDropdown);
                setIsOpen(false);
              }}
              className="relative flex h-11 w-11 items-center justify-center rounded-xl border border-ink-200 text-ink-700 hover:bg-brand-50">
              <Bell className="h-5 w-5" aria-hidden="true" />
              {unreadCount > 0 && <span className="absolute -right-1 -top-1 flex min-h-5 min-w-5 items-center justify-center rounded-full bg-brand-700 px-1 text-[10px] font-bold text-white">{unreadCount > 99 ? '99+' : unreadCount}</span>}
            </button>

            {showNotifDropdown && (
              <div className="fixed inset-x-4 top-[80px] overflow-hidden rounded-2xl border border-ink-200 bg-white shadow-popover lg:absolute lg:inset-x-auto lg:right-0 lg:top-full lg:mt-2 lg:w-[360px]">
                <div className="flex items-center justify-between gap-3 border-b border-ink-200 bg-ink-50 px-4 py-3">
                  <h2 className="text-sm font-semibold text-ink-900">Notifications</h2>
                  <button type="button" className="rounded-lg p-2 text-ink-600 hover:bg-ink-100" onClick={() => setShowNotifDropdown(false)} aria-label="Close notifications">
                    <X className="h-4 w-4" />
                  </button>
                </div>
                <div className="max-h-[60vh] overflow-y-auto">
                  {inboxError && <p role="alert" className="p-3 text-sm text-red-700">{inboxError}</p>}
                  {syncing ? <p role="status" className="p-4 text-sm text-ink-600">Loading notifications…</p> :
                    notifications.length === 0 && !inboxError ? (
                      <div className="flex flex-col items-center gap-2 p-7 text-sm text-ink-600">
                        <CheckCircle2 className="h-7 w-7 text-brand-600" /> You are all caught up!
                      </div>
                    ) : notifications.map(notif => (
                      <button type="button" key={notif.id} onClick={() => handleNotificationClick(notif)}
                        className={`flex w-full gap-3 border-b border-ink-100 px-4 py-3.5 text-left hover:bg-brand-50 ${!notif.is_read ? 'bg-brand-50/60' : 'bg-white'}`}>
                        <span aria-hidden="true" className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${!notif.is_read ? 'bg-brand-700' : 'bg-transparent'}`} />
                        <span className="min-w-0">
                          <span className={`block text-sm leading-relaxed ${!notif.is_read ? 'font-semibold text-ink-900' : 'text-ink-600'}`}>{notif.message}</span>
                          <span className="mt-1 block text-xs text-ink-500">{new Date(notif.created_at).toLocaleDateString()} · {new Date(notif.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                        </span>
                      </button>
                    ))}
                </div>
              </div>
            )}
          </div>
        )}

        <button type="button"
          className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-ink-200 text-brand-900 lg:hidden ${token ? '' : 'ml-auto'}`}
          onClick={() => { setIsOpen(!isOpen); setShowNotifDropdown(false); }}
          aria-expanded={isOpen} aria-label="Toggle menu" aria-controls="mobile-navigation">
          {isOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>
      {isOpen && (
        <div id="mobile-navigation" className="absolute inset-x-0 top-full max-h-[75vh] overflow-auto border-b border-ink-200 bg-white px-4 pb-5 pt-3 shadow-popover lg:hidden">
          <div className="space-y-1">
            {navItems.map(({ path, label, icon: Icon }) => <Link key={path} to={path} onClick={closeMenus}
              aria-current={location.pathname === path ? 'page' : undefined} className={navClass(path)}>
              <Icon className="h-4 w-4" aria-hidden="true" /> {label === 'Saved' ? 'Saved Properties' : label}
            </Link>)}
            {token ? (
              <button type="button" onClick={handleLogout} className="flex min-h-11 w-full items-center gap-2 rounded-lg px-3 text-left text-sm font-semibold text-red-700 hover:bg-red-50">
                <LogOut className="h-4 w-4" /> Logout
              </button>
            ) : (
              <div className="grid grid-cols-2 gap-2 pt-3">
                <Link to="/login" onClick={closeMenus} className="dh-secondary">Log in</Link>
                <Link to="/register" onClick={closeMenus} className="dh-primary">Sign up</Link>
              </div>
            )}
          </div>
        </div>
      )}
    </nav>
  );
};

export default Navbar;
