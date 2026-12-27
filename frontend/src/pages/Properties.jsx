import { useState, useEffect, useCallback } from 'react';
import api from '../api';
import useLatestRequest from '../hooks/useLatestRequest';
import { filterParams } from '../requests';
import LoadError from '../components/LoadError';
import PropertyCard, { PropertyCardGrid, PropertyCardSkeletons } from '../components/PropertyCard';
import PropertyFilters, { EMPTY_PROPERTY_FILTERS } from '../components/PropertyFilters';
import EmptyProperties from '../components/EmptyProperties';

const Properties = () => {
  const [properties, setProperties] = useState([]);
  const [loading, setLoading] = useState(true);
  
  const [error, setError] = useState('');
  const [filters, setFilters] = useState(EMPTY_PROPERTY_FILTERS);
  const [appliedFilters, setAppliedFilters] = useState(EMPTY_PROPERTY_FILTERS);
  const latest = useLatestRequest();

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

  const fetchProperties = (searchFilters) => {
    setLoading(true);
    setError('');
    setAppliedFilters(searchFilters);
    void readProperties(searchFilters);
  };

  useEffect(() => {
    void readProperties(EMPTY_PROPERTY_FILTERS);
  }, [readProperties]);

  const applyFilters = (e) => {
    e.preventDefault();
    fetchProperties(filters);
  };

  const clearFilters = () => {
    setFilters(EMPTY_PROPERTY_FILTERS);
    fetchProperties(EMPTY_PROPERTY_FILTERS);
  };

  return (
    <div className="space-y-6 pb-10">
      <header className="dh-page-header">
        <h1 className="dh-page-title">Explore properties</h1>
        <p className="mt-2 text-sm text-ink-600">Filter by location, property type, bedrooms and monthly rent.</p>
      </header>
      <div className="grid gap-6 lg:grid-cols-[260px_minmax(0,1fr)] xl:grid-cols-[280px_minmax(0,1fr)]">
        <aside className="dh-panel self-start p-5 lg:sticky lg:top-24">
          <PropertyFilters compact filters={filters} onChange={setFilters} onSubmit={applyFilters} onClear={clearFilters} />
        </aside>
        <section aria-label="Search results" className="min-w-0 space-y-4">
          <div className="flex min-h-9 flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold text-ink-900">Search results</h2>
            {!loading && !error && <span className="text-sm text-ink-600" role="status">
              {properties.length} {properties.length === 1 ? 'property' : 'properties'} available
            </span>}
          </div>
          {loading ? <PropertyCardSkeletons compact /> : error ? (
            <LoadError message={error} onRetry={() => fetchProperties(appliedFilters)} />
          ) : properties.length === 0 ? (
            <EmptyProperties message="Try adjusting the filters or searching in another city.">
              <button type="button" onClick={clearFilters} className="dh-secondary">Clear all filters</button>
            </EmptyProperties>
          ) : (
            <PropertyCardGrid compact>
              {properties.map(property => <PropertyCard key={property.id} property={property} />)}
            </PropertyCardGrid>
          )}
        </section>
      </div>
    </div>
  );
};

export default Properties;
