import { useState, useEffect, useCallback } from 'react';
import api from '../api';
import { Sparkles } from 'lucide-react';
import PropertyCard, { PropertyCardGrid, PropertyCardSkeletons } from './PropertyCard';
import LoadError from './LoadError';
import useLatestRequest from '../hooks/useLatestRequest';

export default function RecommendedProperties() {
  const [recommendations, setRecommendations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const latest = useLatestRequest();

  const read = useCallback(async () => {
    const request = latest.start();
    try {
      const { data } = await api.get('/properties/recommendations/me', { signal: request.signal });
      if (request.isCurrent()) setRecommendations(data);
    } catch {
      if (request.isCurrent()) setError('Unable to load recommendations.');
    } finally {
      if (request.isCurrent()) setLoading(false);
    }
  }, [latest]);

  useEffect(() => { void read(); }, [read]);
  const retry = () => { setLoading(true); setError(''); void read(); };

  if (!loading && !error && recommendations.length === 0) return null;

  return (
    <section className="mt-10 space-y-5">
      <h2 className="flex items-center gap-2 text-xl font-semibold text-ink-900">
        <Sparkles className="h-5 w-5 text-brand-700" /> Recommended for you
      </h2>
      {loading ? <PropertyCardSkeletons count={4} /> : error ? (
        <LoadError message={error} onRetry={retry} />
      ) : (
        <PropertyCardGrid>
          {recommendations.map(property => <PropertyCard key={property.id} property={property} />)}
        </PropertyCardGrid>
      )}
    </section>
  );
}
