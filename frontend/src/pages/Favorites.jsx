import { useState, useEffect, useCallback, useRef } from 'react';
import { Link } from 'react-router-dom';
import api from '../api';
import { Heart } from 'lucide-react';
import PropertyCard, { PropertyCardGrid, PropertyCardSkeletons } from '../components/PropertyCard';
import EmptyProperties from '../components/EmptyProperties';
import LoadError from '../components/LoadError';
import useLatestRequest from '../hooks/useLatestRequest';

export default function Favorites() {
  const [favorites, setFavorites] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState([]);
  const pending = useRef(new Set());
  const latest = useLatestRequest();

  const readFavorites = useCallback(async () => {
    const request = latest.start();
    try {
      const { data } = await api.get('/properties/me/favorites', { signal: request.signal });
      if (request.isCurrent()) setFavorites(data);
    } catch {
      if (request.isCurrent()) setError('Failed to load your saved properties.');
    } finally {
      if (request.isCurrent()) setLoading(false);
    }
  }, [latest]);

  useEffect(() => { void readFavorites(); }, [readFavorites]);

  const refresh = () => {
    if (pending.current.size) return;
    setLoading(true);
    setError('');
    void readFavorites();
  };

  const remove = async id => {
    if (pending.current.has(id) || error) return;
    pending.current.add(id);
    setSaving([...pending.current]);
    try {
      const { data } = await api.post(`/properties/${id}/favorite`);
      if (data.is_favorite === false) setFavorites(previous => previous.filter(p => p.id !== id));
      else if (data.is_favorite !== true) setError('Saved property status could not be confirmed. Refresh before trying again.');
    } catch {
      setError('Unable to confirm the change. Refresh your saved properties before trying again.');
    } finally {
      pending.current.delete(id);
      setSaving([...pending.current]);
    }
  };

  return (
    <div className="space-y-6 pb-10">
      <header className="dh-page-header flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="dh-page-title">Saved properties</h1>
          {!loading && !error && <p className="mt-2 text-sm text-ink-600" role="status">
            {favorites.length} saved {favorites.length === 1 ? 'property' : 'properties'}
          </p>}
        </div>
        <Link to="/properties" className="dh-secondary">Explore properties</Link>
      </header>
      {loading ? <PropertyCardSkeletons count={4} /> : error ? (
        <LoadError message={error} onRetry={saving.length ? undefined : refresh} />
      ) : favorites.length === 0 ? (
        <EmptyProperties icon={Heart} title="No saved properties yet" message="Save a property using its heart button to revisit it here.">
          <Link to="/properties" className="dh-primary">Explore properties</Link>
        </EmptyProperties>
      ) : (
        <PropertyCardGrid>
          {favorites.map(property => <PropertyCard key={property.id} property={property} saved
            onFavorite={() => remove(property.id)} favoriteDisabled={saving.includes(property.id)} />)}
        </PropertyCardGrid>
      )}
    </div>
  );
}
