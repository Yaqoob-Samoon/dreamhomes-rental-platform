import { Search, SlidersHorizontal } from 'lucide-react';

export const EMPTY_PROPERTY_FILTERS = Object.freeze({
  city: '', property_type: '', bedrooms: '', min_rent: '', max_rent: '',
});
const propertyTypes = ['Apartment', 'House', 'Villa', 'Studio', 'Room', 'Commercial'];

export default function PropertyFilters({ filters, onChange, onSubmit, onClear, compact = false }) {
  const change = event => onChange({ ...filters, [event.target.name]: event.target.value });

  return (
    <form onSubmit={onSubmit} className={compact ? 'space-y-4' : 'dh-search-panel'}>
      {compact && (
        <div className="flex items-center justify-between gap-3 border-b border-ink-200 pb-4">
          <h2 className="flex items-center gap-2 text-base font-semibold text-ink-900">
            <SlidersHorizontal className="h-4 w-4 text-brand-700" /> Filters
          </h2>
          <button type="button" onClick={onClear} className="text-sm font-semibold text-brand-700 hover:underline">Clear all</button>
        </div>
      )}
      <div className={compact ? 'space-y-4' : 'grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-[1.1fr_1fr_.7fr_1.4fr_auto] lg:items-end'}>
        <label className="dh-field-label">
          City
          <input type="text" name="city" placeholder="e.g. Karachi" className="dh-field" value={filters.city} onChange={change} />
        </label>
        <label className="dh-field-label">
          Property type
          <select name="property_type" className="dh-field" value={filters.property_type} onChange={change}>
            <option value="">All types</option>
            {propertyTypes.map(type => <option key={type} value={type}>{type}</option>)}
          </select>
        </label>
        <label className="dh-field-label">
          Bedrooms
          <input type="number" name="bedrooms" min="1" step="1" placeholder="Any" className="dh-field" value={filters.bedrooms} onChange={change} />
        </label>
        <fieldset className="min-w-0">
          <legend className="dh-field-label mb-2">Monthly rent (PKR)</legend>
          <div className="grid grid-cols-2 gap-2">
            <input type="number" name="min_rent" min="0" step="any" placeholder="Min" aria-label="Minimum monthly rent (PKR)" className="dh-field" value={filters.min_rent} onChange={change} />
            <input type="number" name="max_rent" min={filters.min_rent || 0} step="any" placeholder="Max" aria-label="Maximum monthly rent (PKR)" className="dh-field" value={filters.max_rent} onChange={change} />
          </div>
        </fieldset>
        <button type="submit" className={`dh-primary ${compact ? 'w-full' : 'sm:col-span-2 lg:col-span-1'}`}>
          <Search aria-hidden="true" className="h-4 w-4" /> {compact ? 'Apply filters' : 'Find homes'}
        </button>
      </div>
    </form>
  );
}
