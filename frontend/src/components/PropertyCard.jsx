import { Link } from 'react-router-dom';
import { MapPin, Bed, Bath, Maximize, Heart, Images, ArrowUpRight, Star } from 'lucide-react';
import PropertyPhoto from './PropertyPhoto';
import { propertyTypeLabel } from '../propertyFilters';

const number = value => value != null && value !== '' && Number.isFinite(Number(value)) ? Number(value) : null;
const format = value => new Intl.NumberFormat('en-PK', { maximumFractionDigits: 2 }).format(value);

export default function PropertyCard({ property, saved = false, onFavorite, favoriteDisabled = false }) {
  const title = property.title || 'Property';
  const photos = Array.isArray(property.images) ? property.images : [];
  const city = [property.location, property.city].filter(Boolean).join(', ');
  const rent = number(property.rent);
  const bedrooms = number(property.bedrooms);
  const bathrooms = number(property.bathrooms);
  const area = number(property.area);
  const rating = number(property.rating);

  return (
    <article className="dh-listing-card group relative">
      <Link to={`/property/${property.id}`} className="flex h-full min-w-0 flex-col rounded-2xl">
        <div className="relative aspect-[4/3] overflow-hidden rounded-t-2xl bg-ink-100">
          <PropertyPhoto src={photos[0]?.image_url} alt={title}
            className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]" />
          {property.property_type && (
            <span className="absolute left-3 top-3 rounded-lg bg-white/95 px-2.5 py-1.5 text-xs font-semibold text-ink-900">
              {propertyTypeLabel(property.property_type)}
            </span>
          )}
          {photos.length > 1 && (
            <span className="absolute bottom-3 right-3 flex items-center gap-1 rounded-lg bg-ink-950/80 px-2 py-1 text-xs text-white">
              <Images className="h-3.5 w-3.5" aria-hidden="true" /> {photos.length}
              <span className="sr-only">photos</span>
            </span>
          )}
          {String(property.status).toUpperCase() === 'RENTED' && (
            <span className="absolute bottom-3 left-3 rounded-lg bg-ink-950/80 px-2 py-1 text-xs font-semibold text-white">Rented</span>
          )}
        </div>

        <div className="flex flex-1 flex-col p-4 sm:p-5">
          <div className="flex items-baseline flex-wrap gap-x-1.5">
            {rent !== null && <><span className="text-[21px] font-bold tracking-tight text-brand-900">PKR {format(rent)}</span>
              <span className="text-xs font-medium text-ink-600">/ month</span></>}
          </div>
          <div className="mt-2 flex items-start justify-between gap-2">
            <h3 className="min-w-0 font-semibold tracking-tight text-ink-900 line-clamp-2">{title}</h3>
            {rating !== null && rating > 0 && (
              <span className="flex shrink-0 items-center gap-1 text-xs font-semibold text-ink-700">
                <Star aria-hidden="true" className="h-3.5 w-3.5 fill-amber-400 text-amber-500" />
                {rating.toFixed(1)}
              </span>
            )}
          </div>
          {city && <p className="mt-2 flex items-center gap-1.5 text-sm text-ink-600">
            <MapPin aria-hidden="true" className="h-4 w-4 shrink-0 text-brand-700" />
            <span className="truncate">{city}</span>
          </p>}
          <div className="mt-auto pt-4">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-ink-200 pt-3 text-xs font-medium text-ink-700">
              {bedrooms !== null && <span className="inline-flex items-center gap-1"><Bed className="h-4 w-4 text-ink-500" aria-hidden="true" /> {bedrooms} beds</span>}
              {bathrooms !== null && <span className="inline-flex items-center gap-1"><Bath className="h-4 w-4 text-ink-500" aria-hidden="true" /> {bathrooms} baths</span>}
              {area !== null && <span className="inline-flex items-center gap-1"><Maximize className="h-3.5 w-3.5 text-ink-500" aria-hidden="true" /> {format(area)} sqft</span>}
              <ArrowUpRight aria-hidden="true" className="ml-auto h-4 w-4 text-brand-700" />
            </div>
          </div>
        </div>
      </Link>
      {onFavorite && (
        <button type="button" onClick={onFavorite} disabled={favoriteDisabled} aria-pressed={saved}
          aria-label={saved ? `Remove ${title} from saved properties` : `Save ${title}`}
          className="absolute right-3 top-3 flex h-10 w-10 items-center justify-center rounded-full bg-white/95 text-ink-800 shadow-sm hover:bg-white disabled:opacity-50">
          <Heart className={`h-5 w-5 ${saved ? 'fill-red-500 text-red-500' : ''}`} strokeWidth={1.8} />
        </button>
      )}
    </article>
  );
}

export function PropertyCardGrid({ children, compact = false }) {
  return <div className={`grid grid-cols-1 gap-5 sm:grid-cols-2 ${compact ? 'xl:gap-6' : 'lg:grid-cols-3 xl:grid-cols-4 xl:gap-6'}`}>{children}</div>;
}

export function PropertyCardSkeletons({ compact = false, count = 6 }) {
  return (
    <div role="status" aria-label="Loading properties">
      <PropertyCardGrid compact={compact}>
        {Array.from({ length: count }, (_, index) => (
          <div key={index} aria-hidden="true" className="dh-listing-card animate-pulse">
            <div className="aspect-[4/3] rounded-t-2xl bg-ink-100" />
            <div className="space-y-3 p-5">
              <div className="h-5 w-1/2 rounded bg-ink-100" />
              <div className="h-4 w-4/5 rounded bg-ink-100" />
              <div className="h-3 w-2/3 rounded bg-ink-100" />
              <div className="mt-4 h-3 w-full rounded bg-ink-100" />
            </div>
          </div>
        ))}
      </PropertyCardGrid>
    </div>
  );
}
