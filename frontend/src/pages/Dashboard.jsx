import { useState, useEffect, useRef } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import api from '../api';
import RentalCard from '../components/RentalCard';
import PropertyPhoto from '../components/PropertyPhoto';
import { allowed, command, decisionReason, requestError } from '../workflows';
import { 
  Home, Edit, Trash2, Plus, Loader2, MapPin, 
  CheckCircle, XCircle, FileText, Clock, Users, Calendar, Building, Send, RotateCw
} from 'lucide-react';
import RecommendedProperties from '../components/RecommendedProperties';

function Dashboard() {
  const location = useLocation();
  return <DashboardView key={location.key} />;
}

function DashboardView() {
  const [params, setParams] = useSearchParams();
  const [data, setData] = useState(null);
  const { state } = useLocation();
  const [error, setError] = useState(state?.error || '');
  const [loadFailed, setLoadFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const pending = useRef(false);
  const refresh = () => {
    setData(null);
    setLoadFailed(false);
    setRevision(value => value + 1);
  };

  useEffect(() => {
    const controller = new AbortController();
    api.get('/dashboard', { signal: controller.signal }).then(response => {
      if (!controller.signal.aborted) setData(response.data);
    }).catch(err => {
      if (!controller.signal.aborted) {
        setLoadFailed(true);
        setError(requestError(err));
      }
    });
    return () => controller.abort();
  }, [revision]);

  const submit = async (kind, record, action, fields) => {
    if (pending.current) return;
    if (action === 'delete' && !window.confirm('Permanently delete this listing?')) return;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      await api.request(command(kind, record, action, fields));
    } catch (err) {
      setError(requestError(err));
    } finally {
      refresh();
      pending.current = false;
      setBusy(false);
    }
  };

  if (!data) return (
    <div className="py-12 text-center">
      {loadFailed ? <><p role="alert">{error}</p><button className="underline" onClick={() => { setError(''); refresh(); }}>Refresh dashboard</button></>
        : <Loader2 aria-label="Loading dashboard" className="mx-auto animate-spin" />}
    </div>
  );

  const userRole = data.role;
  const target = Number(params.get('property'));
  const prioritize = rows => [...rows].sort((a, b) =>
    Number((b.property_id ?? b.id) === target) - Number((a.property_id ?? a.id) === target));
  const properties = prioritize(data.properties);
  const applications = prioritize(data.applications);
  const rentals = prioritize(data.rentals);
  const tab = params.get('tab');
  const activeTab = ['applications', 'rentals'].includes(tab) ? tab :
    userRole === 'LANDLORD' ? 'properties' : 'applications';
  const setActiveTab = tab => setParams({ tab });

  const renderAppStatusBadge = (status) => {
    switch(status) {
      case 'WITHDRAWN':
        return <span className="rounded-full bg-ink-100 px-3 py-1 text-xs font-semibold">Withdrawn</span>;
      case 'APPROVED':
        return <span className="bg-emerald-100 text-emerald-800 border border-emerald-200 px-2.5 py-1 rounded-full text-[10px] uppercase tracking-wider font-bold flex items-center gap-1 w-fit"><CheckCircle className="w-3.5 h-3.5"/> Approved</span>;
      case 'REJECTED':
        return <span className="bg-red-50 text-red-700 border border-red-200 px-2.5 py-1 rounded-full text-[10px] uppercase tracking-wider font-bold flex items-center gap-1 w-fit"><XCircle className="w-3.5 h-3.5"/> Rejected</span>;
      default:
        return <span className="bg-amber-100 text-amber-800 border border-amber-200 px-2.5 py-1 rounded-full text-[10px] uppercase tracking-wider font-bold flex items-center gap-1 w-fit"><Clock className="w-3.5 h-3.5"/> Pending</span>;
    }
  };

  const renderPropertyStatusBadge = (status) => {
    switch(status) {
      case 'RESTRICTED':
      case 'ARCHIVED':
      case 'SUSPENDED':
        return <span className="rounded-full bg-white px-3 py-1 text-xs font-semibold">{status}</span>;
      case 'PUBLISHED':
        return <span className="bg-emerald-500/90 text-white border border-emerald-400 px-3 py-1 rounded-full text-xs font-semibold backdrop-blur-md shadow-sm">Published Live</span>;
      case 'PENDING_REVIEW':
        return <span className="bg-amber-500/90 text-white border border-amber-400 px-3 py-1 rounded-full text-xs font-semibold backdrop-blur-md shadow-sm">Pending Approval</span>;
      case 'REJECTED':
        return <span className="bg-red-500/90 text-white border border-red-400 px-3 py-1 rounded-full text-xs font-semibold backdrop-blur-md shadow-sm">Rejected</span>;
      case 'EXPIRED':
        return <span className="bg-rose-500/90 text-white border border-rose-400 px-3 py-1 rounded-full text-xs font-semibold backdrop-blur-md shadow-sm">Expired</span>;
      case 'RENTED':
        return <span className="bg-ink-800/90 text-white border border-ink-600 px-3 py-1 rounded-full text-xs font-semibold backdrop-blur-md shadow-sm">Rented Out</span>;
      default: 
        return <span className="bg-white/90 text-ink-800 border border-ink-200 px-3 py-1 rounded-full text-xs font-semibold backdrop-blur-md shadow-sm">Draft (Not Live)</span>;
    }
  };

  const pendingCount = applications.filter(app => app.status === 'PENDING').length;
  const activeRentals = rentals.filter(rental => ['RESERVED', 'CONFIRMED'].includes(rental.status)).length;
  const summary = [
    ...(userRole === 'LANDLORD' ? [{ label: 'My listings', value: properties.length, icon: Building, tab: 'properties' }] : []),
    { label: userRole === 'LANDLORD' ? 'Received applications' : 'My applications', value: applications.length, icon: FileText, tab: 'applications' },
    { label: 'Pending applications', value: pendingCount, icon: Clock, tab: 'applications' },
    { label: 'Active rentals & reservations', value: activeRentals, icon: Home, tab: 'rentals' },
  ];

  return (
    <div className="space-y-6 pb-12 font-sans text-ink-900">
      
      {/* Header Area */}
      <div className="dh-page-header flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="dh-page-title">
            {userRole === 'LANDLORD' ? 'Landlord' : 'Tenant'} Dashboard
          </h1>
          <p className="mt-2 text-sm text-ink-600">{userRole === 'LANDLORD'
            ? 'Manage your listings, applications and rental relationships.'
            : 'Track your applications, reservations and reviews.'}</p>
        </div>
        {userRole === 'LANDLORD' && (
          <Link 
            to="/create-property" 
            className="dh-primary"
          >
            <Plus className="w-4 h-4" strokeWidth={2} />
            List New Property
          </Link>
        )}
      </div>

      {error && (
        <div role="alert" className="bg-red-50 text-red-600 p-4 rounded-2xl mb-8 border border-red-100 font-medium text-sm">
          {error}
        </div>
      )}

      <section aria-label="Dashboard summary" className={`grid grid-cols-2 gap-3 ${summary.length === 4 ? 'lg:grid-cols-4' : 'md:grid-cols-3'}`}>
        {summary.map(({ label, value, icon: Icon, tab: destination }) => (
          <button type="button" key={label} onClick={() => setActiveTab(destination)}
            className="dh-panel flex flex-col items-start gap-3 p-4 text-left hover:border-brand-300 sm:p-5">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-700"><Icon className="h-5 w-5" aria-hidden="true" /></span>
            <span className="text-3xl font-semibold tracking-tight text-ink-900 tabular-nums">{value}</span>
            <span className="text-sm font-medium leading-tight text-ink-600">{label}</span>
          </button>
        ))}
      </section>

      {/* Tabs Navigation */}
      <div className="flex flex-wrap items-center gap-1 rounded-xl border border-ink-200 bg-white p-1.5">
        {userRole === 'LANDLORD' && (
          <button
            aria-pressed={activeTab === 'properties'} onClick={() => setActiveTab('properties')}
            className={`py-2.5 px-5 font-semibold text-sm rounded-lg transition-all duration-150 whitespace-nowrap flex items-center gap-2 ${activeTab === 'properties' ? 'bg-brand-50 text-brand-800' : 'text-[#4d5d52] hover:text-[#1c2c22]'}`}
          >
            <Building className="w-4 h-4" /> My Properties
            <span className={`text-[10px] px-2 py-0.5 rounded-full font-bold ${activeTab === 'properties' ? 'bg-[#1c2c22] text-white' : 'bg-[#dce2d9] text-[#4d5d52]'}`}>{properties.length}</span>
          </button>
        )}
        <button
          aria-pressed={activeTab === 'applications'} onClick={() => setActiveTab('applications')}
          className={`py-2.5 px-5 font-semibold text-sm rounded-lg transition-all duration-150 whitespace-nowrap flex items-center gap-2 ${activeTab === 'applications' ? 'bg-brand-50 text-brand-800' : 'text-[#4d5d52] hover:text-[#1c2c22]'}`}
        >
          <FileText className="w-4 h-4" /> 
          {userRole === 'LANDLORD' ? 'Received Applications' : 'My Applications'} 
          {userRole === 'LANDLORD' && pendingCount > 0 && (
            <span className="bg-amber-100 text-amber-900 text-xs font-semibold px-2 py-0.5 rounded-full">
              {pendingCount} New
            </span>
          )}
        </button>
        <button aria-pressed={activeTab === 'rentals'} onClick={() => setActiveTab('rentals')}
          className={`py-2.5 px-5 font-semibold text-sm rounded-lg ${activeTab === 'rentals' ? 'bg-brand-50 text-brand-800' : 'text-[#4d5d52]'}`}>
          My Rentals ({rentals.length})
        </button>
        <button disabled={busy} onClick={() => { setError(''); refresh(); }} aria-label="Refresh dashboard" className="p-3">
          <RotateCw className="w-4 h-4" />
        </button>
      </div>

      {activeTab === 'rentals' && (
        <div className="space-y-4">
          {!rentals.length && <p className="p-8 text-center">No rentals yet. Approved applications create reservations.</p>}
          {rentals.map(row => <RentalCard key={row.id} rental={row} busy={busy} submit={submit} />)}
        </div>
      )}

      {/* TAB 1: PROPERTIES (Landlord Only) */}
      {activeTab === 'properties' && userRole === 'LANDLORD' && (
        <>
          {properties.length === 0 ? (
            <div className="bg-[#f7f8f5] border border-[#dce2d9] rounded-3xl px-6 py-12 text-center shadow-sm">
              <div className="bg-white border border-[#dce2d9] w-14 h-14 rounded-full flex items-center justify-center mx-auto mb-4">
                <Home className="w-6 h-6 text-[#4d5d52]" strokeWidth={2} />
              </div>
              <h3 className="text-lg font-bold text-[#1c2c22] mb-1">No properties listed yet</h3>
              <p className="text-[#4d5d52] mb-5 text-sm">Start generating rental income by listing your first property.</p>
              <Link to="/create-property" className="text-[#1c2c22] font-semibold text-sm underline hover:text-[#2c6545] transition-colors">
                Click here to get started
              </Link>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
              {properties.map((property) => (
                <div key={property.id} className="dh-panel overflow-hidden group flex flex-col">
                  <div className="relative h-48 bg-ink-100">
                    <PropertyPhoto src={property.images?.[0]?.image_url} alt={property.title} className="h-full w-full object-cover" />
                    <div className="absolute top-4 left-4">
                      {renderPropertyStatusBadge(property.restricted && property.status !== 'RENTED'
                        ? 'RESTRICTED' : property.expired ? 'EXPIRED' : property.status)}
                    </div>
                  </div>

                  <div className="p-5 flex flex-col flex-1 justify-between">
                    <div>
                      <h3 className="text-base font-semibold text-[#1c2c22] truncate mb-2" title={property.title}>
                        {property.title}
                      </h3>
                      <div className="space-y-1.5 mb-5">
                        <div className="flex items-center text-[#4d5d52] text-[13px]">
                          <MapPin className="w-3.5 h-3.5 mr-1.5 shrink-0" />
                          <span className="truncate">{property.location}, {property.city}</span>
                        </div>
                        <div className="flex items-baseline text-[#1c2c22] font-bold tabular-nums">
                          PKR {property.rent.toLocaleString()} <span className="text-[#617066] text-xs font-medium ml-1">/ month</span>
                        </div>
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-2 border-t border-[#dce2d9]/60 pt-4">
                      {property.status === 'REJECTED' && allowed(property, 'edit') &&
                        <p className="text-sm col-span-2">Correct the listing to return it to Draft, then submit for review.</p>}
                      {!property.actions.length && <p className="col-span-2 text-sm">Listing changes are unavailable.</p>}
                      {property.expires_at && !property.restricted && property.status === 'PUBLISHED' && !property.expired &&
                        <p className="col-span-2 text-sm">Expires {new Date(property.expires_at + 'Z').toLocaleDateString()}</p>}
                      {allowed(property, 'submit') && (
                        <button 
                          disabled={busy} onClick={() => submit('property', property, 'submit')}
                          className="col-span-2 flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl text-[13px] font-semibold bg-[#1c2c22] text-white hover:bg-[#2c6545] transition-all shadow-sm"
                        >
                          <Send className="w-3.5 h-3.5" />
                          Submit for Review
                        </button>
                      )}

                      {allowed(property, 'renew') && (
                        <button 
                          disabled={busy} onClick={() => submit('property', property, 'renew')}
                          className="col-span-2 flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl text-[13px] font-semibold bg-[#2c6545] text-white hover:bg-[#2c483a] transition-all shadow-sm"
                        >
                          <RotateCw className="w-3.5 h-3.5" />
                          Renew Listing (30 Days)
                        </button>
                      )}
                      
                      {allowed(property, 'edit') && <Link
                        to={`/edit-property/${property.id}`} 
                        className="flex items-center justify-center gap-1.5 py-2 px-2 rounded-xl text-xs font-semibold bg-[#f7f8f5] border border-[#dce2d9] text-[#1c2c22] hover:bg-ink-50 transition-colors col-span-1"
                      >
                        <Edit className="w-3.5 h-3.5" /> Edit
                      </Link>}

                      {allowed(property, 'delete') && <button
                        disabled={busy} onClick={() => submit('property', property, 'delete')}
                        className="flex items-center justify-center gap-1.5 py-2 px-2 rounded-xl text-xs font-semibold bg-red-50 text-red-600 hover:bg-red-100 transition-colors col-span-1"
                      >
                        <Trash2 className="w-3.5 h-3.5" /> Delete
                      </button>}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {/* TAB 2: APPLICATIONS */}
      {activeTab === 'applications' && (
        <div className="space-y-4">
          {applications.length === 0 ? (
            <div className="bg-[#f7f8f5] border border-[#dce2d9] rounded-3xl px-6 py-12 text-center shadow-sm">
              <div className="bg-white border border-[#dce2d9] w-14 h-14 rounded-full flex items-center justify-center mx-auto mb-4">
                <FileText className="w-6 h-6 text-[#4d5d52]" strokeWidth={2} />
              </div>
              <h3 className="text-lg font-bold text-[#1c2c22] mb-1">No applications found</h3>
              <p className="text-[#4d5d52] text-sm">
                {userRole === 'LANDLORD' 
                  ? "You haven't received any rental applications yet." 
                  : "You haven't applied for any properties yet."}
              </p>
            </div>
          ) : (
            applications.map((app) => (
              <div key={app.id} className="dh-panel p-5 md:p-6 flex flex-col md:flex-row gap-6 md:items-center justify-between">
                
                <div className="space-y-3 flex-1 min-w-0 break-words">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="bg-[#f7f8f5] border border-[#dce2d9] text-[#4d5d52] px-2 py-1 rounded font-mono text-[10px] font-bold">App ID: #{app.id}</span>
                    {renderAppStatusBadge(app.status)}
                    <span className="text-[10px] font-bold text-[#2c6545] bg-[#f7f8f5] border border-[#2c6545]/20 px-2 py-1 rounded-md">Property ID: #{app.property_id}</span>
                  </div>
                  
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mt-3">
                    <div className="flex items-center gap-2 text-sm text-[#1c2c22]">
                      <Calendar className="w-4 h-4 text-ink-400 shrink-0" />
                      <span className="font-medium">Move-in: {app.move_in_date.slice(0, 10)}</span>
                    </div>
                    <div className="flex items-center gap-2 text-sm text-[#1c2c22]">
                      <Users className="w-4 h-4 text-ink-400 shrink-0" />
                      <span className="font-medium">Occupants: {app.occupants}</span>
                    </div>
                  </div>

                  {decisionReason(app) && <p className="text-sm text-[#4d5d52]">{decisionReason(app)}</p>}
                  {app.status === 'PENDING' && userRole === 'LANDLORD' && !allowed(app, 'approve') &&
                    <p className="text-sm">Approval unavailable. Check listing availability and move-in date.</p>}
                  {app.message && (
                    <div className="mt-3 bg-[#f7f8f5] p-4 rounded-xl border border-[#dce2d9]/60">
                      <p className="text-[13px] text-[#4d5d52] italic leading-relaxed">
                        <span className="font-bold not-italic block mb-1 text-[#1c2c22] text-xs">Note from Applicant:</span>
                        "{app.message}"
                      </p>
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap md:flex-col gap-2 shrink-0">
                  {['approve', 'reject', 'withdraw'].map(action => allowed(app, action) && (
                    <button key={action} disabled={busy} onClick={() => submit('application', app, action)}
                      className={`capitalize rounded-xl border px-5 py-2 text-sm font-semibold disabled:opacity-50 ${action === 'approve' ? 'bg-[#2c6545] text-white' : 'border-[#dce2d9] text-red-700'}`}>
                      {action[0].toUpperCase() + action.slice(1)}
                    </button>
                  ))}
                  {allowed(app, 'reapply') && <Link className="underline font-medium" to={`/property/${app.property_id}`}>Review listing and reapply</Link>}
                  {rentals.some(r => r.application_id === app.id) &&
                    <Link className="underline font-medium" to={`/dashboard?tab=rentals&property=${app.property_id}`}>View rental</Link>}
                </div>
              </div>
            ))
          )}
        </div>
      )}
      {userRole === 'TENANT' && activeTab === 'applications' && <RecommendedProperties />}
    </div>
  );
}

export default Dashboard;