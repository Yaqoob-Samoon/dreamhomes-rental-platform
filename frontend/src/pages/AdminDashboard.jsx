import { useState, useEffect, useRef } from 'react';
import { useLocation } from 'react-router-dom';
import api from '../api';
import PropertyPhoto from '../components/PropertyPhoto';
import { Users, ShieldBan, CheckCircle, XCircle, Loader2, UserCheck, Clock, ShieldAlert, LayoutDashboard } from 'lucide-react';

function AdminDashboard() {
  const { key } = useLocation();
  return <AdminView key={key} />;
}

const AdminView = () => {
  const [activeTab, setActiveTab] = useState('properties'); 
  const [users, setUsers] = useState([]);
  const [updatingUser, setUpdatingUser] = useState(null);
  const [pendingProperties, setPendingProperties] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [moderating, setModerating] = useState(false);
  const sending = useRef(false);

  const [revision, setRevision] = useState(0);
  const refresh = () => {
    setError('');
    setLoading(true);
    setRevision(value => value + 1);
  };

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const url = activeTab === 'users' ? '/admin/users' : '/admin/properties/pending?include_version=true';
    api.get(url, { signal }).then(({ data }) => {
      if (signal.aborted) return;
      if (activeTab === 'users') setUsers(data);
      else setPendingProperties(data);
    }).catch(err => {
      if (!signal.aborted) setError(err.response?.status === 403
        ? 'Administrator access required.' : 'Failed to fetch data. Please try again.');
    }).finally(() => {
      if (!signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [activeTab, revision]);

  const changeTab = tab => {
    if (activeTab === tab || sending.current) return;
    setError('');
    setLoading(true);
    setActiveTab(tab);
  };

  const handleToggleBlock = async (userId) => {
    try {
      setUpdatingUser(userId);
      const { data } = await api.put(`/admin/users/${userId}/block`);
      setUsers(current => current.map(user =>
        user.id === userId ? { ...user, is_blocked: data.is_blocked } : user
      ));
    } catch (err) {
      alert(err.response?.data?.detail || "Failed to update user status.");
      refresh();
    } finally {
      setUpdatingUser(null);
    }
  };

  const handlePropertyAction = async ({ id: propertyId, version }, action) => {
    if (sending.current) return;
    sending.current = true;
    setModerating(true);
    try {
      await api.put(`/admin/properties/${propertyId}/status?version=${version}`, { status: action });
      setPendingProperties(rows => rows.filter(p => p.id !== propertyId));
    } catch (err) {
      alert(err.response?.data?.detail || "Failed to moderate property.");
      refresh();
    } finally {
      sending.current = false;
      setModerating(false);
    }
  };

  const roleBadgeClass = (role) =>
    role === 'ADMIN' ? 'bg-[#1c2c22] text-white' :
    role === 'LANDLORD' ? 'bg-[#f7f8f5] text-[#2c6545] border border-[#dce2d9]' :
    'bg-[#f7f8f5] text-[#4d5d52] border border-[#dce2d9]';

  return (
    <div className="space-y-6 pb-12 font-sans text-ink-900 min-h-[70vh]">
      <div className="dh-page-header flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="dh-page-title flex items-center gap-3">
            <span className="w-10 h-10 rounded-xl bg-[#1c2c22] flex items-center justify-center shrink-0 shadow-sm">
              <ShieldAlert className="w-5 h-5 text-white" strokeWidth={2} />
            </span>
            Administration
          </h1>
          <p className="text-[#4d5d52] mt-2 text-sm">Review pending listings and manage account access.</p>
        </div>
      </div>

      {error ? (
        <div className="bg-red-50 text-red-600 p-5 rounded-2xl border border-red-100 font-medium text-sm flex items-center gap-3">
          <ShieldBan className="w-5 h-5 shrink-0" /> <span role="alert">{error}</span>
          <button className="underline" onClick={refresh}>Retry</button>
        </div>
      ) : (
        <>
          {/* Tabs */}
          <div className="flex flex-wrap items-center gap-1 rounded-xl border border-ink-200 bg-white p-1.5">
            <button
              aria-pressed={activeTab === 'properties'} onClick={() => changeTab('properties')}
              className={`flex items-center gap-2 px-5 py-2.5 rounded-lg font-semibold text-sm transition-all duration-150 ${activeTab === 'properties' ? 'bg-brand-50 text-brand-800' : 'text-[#4d5d52] hover:text-[#1c2c22]'}`}
            >
              <LayoutDashboard className="w-4 h-4" /> Pending Reviews
              {pendingProperties.length > 0 && (
                <span className={`text-[10px] px-2 py-0.5 rounded-full font-bold ${activeTab === 'properties' ? 'bg-[#1c2c22] text-white' : 'bg-[#dce2d9] text-[#4d5d52]'}`}>{pendingProperties.length}</span>
              )}
            </button>
            <button
              aria-pressed={activeTab === 'users'} onClick={() => changeTab('users')}
              className={`flex items-center gap-2 px-5 py-2.5 rounded-lg font-semibold text-sm transition-all duration-150 ${activeTab === 'users' ? 'bg-brand-50 text-brand-800' : 'text-[#4d5d52] hover:text-[#1c2c22]'}`}
            >
              <Users className="w-4 h-4" /> User Management
            </button>
          </div>

          {loading ? (
            <div className="flex justify-center items-center min-h-[40vh]">
              <Loader2 className="w-8 h-8 animate-spin text-[#1c2c22]" />
            </div>
          ) : activeTab === 'properties' ? (
            pendingProperties.length === 0 ? (
              <div className="text-center py-24 bg-[#f7f8f5] rounded-3xl border border-[#dce2d9] shadow-sm">
                <div className="w-14 h-14 rounded-full bg-white shadow-sm flex items-center justify-center mx-auto mb-4 border border-[#dce2d9]">
                  <CheckCircle className="w-6 h-6 text-emerald-600" strokeWidth={2} />
                </div>
                <h3 className="text-lg font-bold text-[#1c2c22] mb-1">All Caught Up!</h3>
                <p className="text-[#4d5d52] text-sm">There are no pending properties requiring moderation.</p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                {pendingProperties.map(property => (
                  <div key={property.id} className="dh-panel overflow-hidden">
                    <PropertyPhoto src={property.images?.[0]?.image_url} alt={property.title}
                      className="aspect-[16/9] w-full object-cover" />
                    <div className="p-5 border-b border-[#dce2d9]/60 flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0">
                        <h3 className="font-semibold text-base text-[#1c2c22] mb-1 truncate">{property.title}</h3>
                        <p className="text-xs text-[#4d5d52] truncate">{property.location}, {property.city}</p>
                      </div>
                      <span className="bg-amber-100 text-amber-700 border border-amber-200 text-[10px] uppercase tracking-wider font-bold px-2.5 py-1 rounded-full flex items-center gap-1 shrink-0">
                        <Clock className="w-3 h-3" /> PENDING REVIEW
                      </span>
                    </div>
                    <details className="p-5 text-sm break-words">
                      <summary className="cursor-pointer font-semibold">Review details and photos</summary>
                      <p>{property.property_type} · PKR {property.rent.toLocaleString()} · {property.area} sq ft</p>
                      <p>{property.bedrooms} beds · {property.bathrooms} baths · {property.parking ? 'Parking' : 'No parking'} · {property.furnished ? 'Furnished' : 'Unfurnished'}</p>
                      <p className="my-3">{property.description}</p>
                      <div className="grid gap-2 sm:grid-cols-2">{property.images.map((image, index) => <PropertyPhoto key={image.id} src={image.image_url} alt={`Listing photo ${index + 1}`} className="aspect-[4/3] w-full rounded-lg object-cover" />)}</div>
                    </details>
                    <div className="p-5 flex gap-3 bg-[#f7f8f5]">
                      <button 
                        disabled={moderating} onClick={() => handlePropertyAction(property, 'PUBLISHED')}
                        className="flex-1 bg-emerald-600 hover:bg-emerald-700 text-white py-2.5 rounded-xl font-medium text-sm flex justify-center items-center gap-1.5 transition-colors shadow-sm"
                      >
                        <CheckCircle className="w-4 h-4" /> Publish
                      </button>
                      <button 
                        disabled={moderating} onClick={() => handlePropertyAction(property, 'REJECTED')}
                        className="flex-1 bg-white border border-[#dce2d9] text-red-600 hover:bg-red-50 hover:border-red-200 py-2.5 rounded-xl font-medium text-sm flex justify-center items-center gap-1.5 transition-colors"
                      >
                        <XCircle className="w-4 h-4" /> Reject
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )
          ) : (
            <div className="bg-white border border-[#dce2d9] rounded-2xl shadow-[0_4px_20px_rgb(0,0,0,0.03)] overflow-hidden">
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-[#dce2d9]">
                  <thead className="bg-[#f7f8f5]">
                    <tr>
                      <th className="px-6 py-4 text-left text-[11px] font-bold text-[#617066] uppercase tracking-wider">Name</th>
                      <th className="px-6 py-4 text-left text-[11px] font-bold text-[#617066] uppercase tracking-wider">Email</th>
                      <th className="px-6 py-4 text-left text-[11px] font-bold text-[#617066] uppercase tracking-wider">Role</th>
                      <th className="px-6 py-4 text-left text-[11px] font-bold text-[#617066] uppercase tracking-wider">Status</th>
                      <th className="px-6 py-4 text-right text-[11px] font-bold text-[#617066] uppercase tracking-wider">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#dce2d9]">
                    {users.map(user => (
                      <tr key={user.id} className="hover:bg-ink-50 transition-colors">
                        <td className="px-6 py-4 whitespace-nowrap">
                          <div className="flex items-center gap-3">
                            <div className="w-8 h-8 rounded-full bg-[#1c2c22] text-white flex items-center justify-center text-xs font-bold shrink-0">
                              {(user.name || '?').charAt(0).toUpperCase()}
                            </div>
                            <span className="font-semibold text-[#1c2c22] text-sm">{user.name}</span>
                          </div>
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-[#4d5d52] text-sm">{user.email}</td>
                        <td className="px-6 py-4 whitespace-nowrap">
                          <span className={`px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider ${roleBadgeClass(user.role)}`}>
                            {user.role}
                          </span>
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap">
                          {user.is_blocked ? (
                            <span className="text-red-600 flex items-center gap-1.5 text-xs font-semibold"><ShieldBan className="w-3.5 h-3.5" /> Blocked</span>
                          ) : (
                            <span className="text-emerald-600 flex items-center gap-1.5 text-xs font-semibold"><UserCheck className="w-3.5 h-3.5" /> Active</span>
                          )}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-right">
                          {user.role !== 'ADMIN' && (
                            <button
                              disabled={updatingUser !== null}
                              onClick={() => handleToggleBlock(user.id)}
                              className={`px-4 py-2 rounded-xl text-xs font-semibold transition-colors ${user.is_blocked ? 'bg-[#f7f8f5] border border-[#dce2d9] text-[#1c2c22] hover:bg-ink-50' : 'bg-red-50 text-red-600 hover:bg-red-100'}`}
                            >
                              {user.is_blocked ? 'Unblock' : 'Block User'}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};

export default AdminDashboard;