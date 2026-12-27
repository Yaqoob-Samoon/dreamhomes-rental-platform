import { useState, useEffect, useRef, useCallback } from 'react';
import { Link } from 'react-router-dom';
import api from '../api';
import useLatestRequest from '../hooks/useLatestRequest';
import { filterParams } from '../requests';
import LoadError from '../components/LoadError';
import PropertyCard, { PropertyCardGrid, PropertyCardSkeletons } from '../components/PropertyCard';
import PropertyPhoto from '../components/PropertyPhoto';
import PropertyFilters, { EMPTY_PROPERTY_FILTERS } from '../components/PropertyFilters';
import EmptyProperties from '../components/EmptyProperties';
import { ArrowRight, MapPin, ShieldCheck, FileCheck2, Users } from 'lucide-react';

const QUICK_CITIES = ['Karachi', 'Lahore', 'Islamabad', 'Rawalpindi', 'Hyderabad'];

const TRUST_POINTS = [
  { icon: ShieldCheck, label: 'Moderated listings' },
  { icon: FileCheck2, label: 'Clear rental information' },
  { icon: Users, label: 'Direct contact with landlords' },
];

const Home = () => {
  const [properties, setProperties] = useState([]);
  const [loading, setLoading] = useState(true);
  const [favoriteIds, setFavoriteIds] = useState([]); // ✅ Favorite IDs state

  const [error, setError] = useState('');
  const [appliedFilters, setAppliedFilters] = useState(EMPTY_PROPERTY_FILTERS);
  const latest = useLatestRequest();
  const [favoritesReady, setFavoritesReady] = useState(false);
  const [favoritesError, setFavoritesError] = useState(false);
  const [savingIds, setSavingIds] = useState([]);
  const saving = useRef(new Set());
  const favoriteRequests = useLatestRequest();
  const isSignedIn = Boolean(localStorage.getItem('token'));

  const [filters, setFilters] = useState(EMPTY_PROPERTY_FILTERS);

  const readProperties = useCallback(async (searchFilters) => {
    const request = latest.start();
    try {
      const response = await api.get('/properties/', { params: filterParams(searchFilters), signal: request.signal });
      if (request.isCurrent()) setProperties(response.data);
    } catch {
      if (request.isCurrent()) {
        setProperties([]);
        setError('Unable to load properties. Please try again.');
      }
    } finally {
      if (request.isCurrent()) setLoading(false);
    }
  }, [latest]);

  const readFavorites = useCallback(async () => {
    const request = favoriteRequests.start();
    try {
      const response = await api.get('/properties/me/favorites', { signal: request.signal });
      if (request.isCurrent()) {
        setFavoriteIds(response.data.map(p => p.id));
        setFavoritesReady(true);
      }
    } catch {
      if (request.isCurrent()) setFavoritesError(true);
    }
  }, [favoriteRequests]);

  const fetchProperties = (searchFilters) => {
    setLoading(true);
    setError('');
    setAppliedFilters(searchFilters);
    void readProperties(searchFilters);
  };

  const fetchUserFavorites = () => {
    setFavoritesReady(false);
    setFavoritesError(false);
    void readFavorites();
  };

  useEffect(() => {
    void readProperties(EMPTY_PROPERTY_FILTERS);
    if (isSignedIn) void readFavorites();
  }, [readProperties, readFavorites, isSignedIn]);

  const handleSearch = (e) => {
    e.preventDefault();
    fetchProperties(filters);
    document.getElementById('available-properties')?.scrollIntoView({ block: 'start' });
  };

  const handleQuickCity = (city) => {
    const nextFilters = { ...filters, city: filters.city === city ? '' : city };
    setFilters(nextFilters);
    fetchProperties(nextFilters);
  };

  const handleClearFilters = () => {
    const cleared = EMPTY_PROPERTY_FILTERS;
    setFilters(cleared);
    fetchProperties(cleared);
  };

  const handleFavorite = async (e, propertyId) => {
    e.preventDefault();
    if (!isSignedIn) { alert("Please log in to save properties."); return; }
    if (!favoritesReady || saving.current.has(propertyId)) return;

    saving.current.add(propertyId);
    setSavingIds([...saving.current]);
    try {
      const { data } = await api.post(`/properties/${propertyId}/favorite`);
      setFavoriteIds(previous => data.is_favorite
        ? [...new Set([...previous, propertyId])]
        : previous.filter(id => id !== propertyId));
    } catch {
      // A failed response may have occurred after the server committed the toggle.
      // Disable further toggles until we reconcile instead of guessing or retrying a write.
      setFavoritesReady(false);
      setFavoritesError(true);
    } finally {
      saving.current.delete(propertyId);
      setSavingIds([...saving.current]);
    }
  };

  // Use photography from the currently loaded real marketplace, never a
  // fictional listing or an invented statistic.
  const featured = !loading && !error && properties.find(property => property.images?.[0]?.image_url);

  return (
    <div className="space-y-9 pb-10">
      <section className="dh-hero relative overflow-hidden rounded-[1.75rem] bg-brand-950 text-white">
        <div className={`grid gap-8 p-7 sm:p-10 lg:p-12 ${featured ? 'lg:grid-cols-[1.05fr_.95fr] lg:items-stretch' : 'lg:grid-cols-[1fr_auto] lg:items-center'}`}>
          <div className="flex flex-col justify-center">
            <h1 className="max-w-[15ch] font-serif text-[clamp(2.45rem,5vw,4.5rem)] font-semibold leading-[1.06] tracking-[-0.035em]">
              Find a place that feels like <span className="italic text-[#cfe3cd]">home.</span>
            </h1>
            <p className="mt-5 max-w-lg text-base leading-relaxed text-[#e3ebe3] sm:text-lg">
              Discover homes to rent across Pakistan. Compare listings, connect with landlords and manage your rental in one place.
            </p>
            <Link to="/properties" className="mt-6 inline-flex w-fit items-center gap-2 rounded-xl bg-white px-5 py-3 text-sm font-semibold text-brand-900 hover:bg-brand-50">
              Explore properties <ArrowRight aria-hidden="true" className="h-4 w-4" />
            </Link>
          </div>
          {featured ? (
            <Link to={`/property/${featured.id}`} className="relative block min-h-[220px] overflow-hidden rounded-2xl bg-brand-800 sm:min-h-[280px] lg:min-h-[320px]">
              <PropertyPhoto src={featured.images[0].image_url} alt={featured.title} eager
                className="absolute inset-0 h-full w-full object-cover" />
              <div className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-4 bg-gradient-to-t from-black/85 via-black/45 to-transparent px-5 pb-5 pt-14">
                <div className="min-w-0">
                  <p className="truncate font-semibold text-white">{featured.title}</p>
                  <p className="mt-1 flex items-center gap-1 text-sm text-white/90"><MapPin className="h-4 w-4 shrink-0" />{featured.city}</p>
                </div>
                <ArrowRight className="h-5 w-5 shrink-0" aria-hidden="true" />
              </div>
            </Link>
          ) : (
            <div className="hidden lg:flex flex-col justify-center gap-4 border-l border-white/20 pl-8 text-sm text-white/95">
              {TRUST_POINTS.map(({ icon: Icon, label }) => <span key={label} className="flex items-center gap-3">
                <Icon className="h-5 w-5 text-[#cfe3cd]" aria-hidden="true" />{label}
              </span>)}
            </div>
          )}
        </div>
        <div className="border-t border-white/15 bg-brand-900/60 p-4 sm:p-6 lg:px-9">
          <PropertyFilters filters={filters} onChange={setFilters} onSubmit={handleSearch} />
        </div>
      </section>

      <div className="flex flex-wrap items-center gap-2">
        <span className="mr-1 text-sm font-semibold text-ink-600">Popular cities</span>
        {QUICK_CITIES.map(city => (
          <button type="button" key={city} aria-pressed={filters.city === city}
            onClick={() => handleQuickCity(city)}
            className={`rounded-full border px-4 py-2 text-sm font-medium ${filters.city === city
              ? 'border-brand-700 bg-brand-700 text-white'
              : 'border-ink-200 bg-white text-ink-700 hover:border-brand-500 hover:text-brand-800'}`}>
            {city}
          </button>
        ))}
      </div>

      <section id="available-properties" className="scroll-mt-24 space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="dh-page-title text-[clamp(1.65rem,3vw,2.15rem)]">Available properties</h2>
            {!loading && !error && <p role="status" className="mt-1 text-sm text-ink-600">{properties.length} {properties.length === 1 ? 'listing' : 'listings'}</p>}
          </div>
          {Object.values(appliedFilters).some(Boolean) && <button type="button" onClick={handleClearFilters} className="text-sm font-semibold text-brand-700 hover:underline">Clear filters</button>}
        </div>
        {favoritesError && <LoadError message="Saved property status could not be loaded." onRetry={savingIds.length ? undefined : fetchUserFavorites} />}
        {loading ? <PropertyCardSkeletons count={8} /> : error ? (
          <LoadError message={error} onRetry={() => fetchProperties(appliedFilters)} />
        ) : properties.length === 0 ? (
          <EmptyProperties message="Try changing the filters or search in another city.">
            <button type="button" onClick={handleClearFilters} className="dh-secondary">Clear filters</button>
          </EmptyProperties>
        ) : (
          <PropertyCardGrid>
            {properties.map(property => (
              <PropertyCard key={property.id} property={property}
                saved={favoriteIds.includes(property.id)}
                onFavorite={event => handleFavorite(event, property.id)}
                favoriteDisabled={isSignedIn && (!favoritesReady || savingIds.includes(property.id))} />
            ))}
          </PropertyCardGrid>
        )}
      </section>
    </div>
  );
};

export default Home;
