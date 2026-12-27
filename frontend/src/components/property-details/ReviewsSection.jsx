import { Star } from 'lucide-react';
import LoadError from '../LoadError';
import { Link } from 'react-router-dom';

const StarRow = ({ rating }) => (
  <div className="flex gap-0.5" aria-label={`${rating} out of 5 stars`}>
    {[0, 1, 2, 3, 4].map(i => (
      <Star key={i} className={`w-5 h-5 ${i < rating ? 'text-amber-400 fill-amber-400' : 'text-slate-200 fill-slate-100'}`} />
    ))}
  </div>
);

// Custom empty-state illustration — a simple speech-bubble/star mark,
// no external asset needed.
const NoReviewsIllustration = () => (
  <svg
    width="88"
    height="88"
    viewBox="0 0 88 88"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
  >
    <circle cx="44" cy="44" r="42" className="fill-slate-50" />
    <path
      d="M24 30 H64 A6 6 0 0 1 70 36 V54 A6 6 0 0 1 64 60 H38 L28 68 V60 H24 A6 6 0 0 1 18 54 V36 A6 6 0 0 1 24 30 Z"
      className="fill-white stroke-slate-300"
      strokeWidth="2.5"
    />
    <path
      d="M44 39 L46.2 43.9 L51.5 44.6 L47.7 48.2 L48.7 53.5 L44 50.9 L39.3 53.5 L40.3 48.2 L36.5 44.6 L41.8 43.9 Z"
      className="fill-slate-200"
    />
  </svg>
);

const ReviewsSection = ({
  reviews,
  loading = false,
  error = false,
  onRetry,
  averageRating,
  isTenant,
  propertyId,
}) => {
  return (
    <div className="py-8">
      <h2 className="text-xl font-semibold text-slate-900 mb-8 flex items-center gap-2">
        <Star className="w-5 h-5 fill-slate-900 text-slate-900" />
        {loading || error ? 'Reviews' : reviews.length > 0 ? `${averageRating} \u00b7 ${reviews.length} reviews` : 'No reviews yet'}
      </h2>

      {isTenant && <Link className="underline text-sm text-[#3F6652]" to={`/dashboard?tab=rentals&property=${propertyId}`}>
        Review a confirmed or completed stay in My Rentals
      </Link>}

      {loading ? (
        <p role="status" className="text-sm text-slate-600">Loading reviews…</p>
      ) : error ? (
        <LoadError message="Reviews could not be loaded." onRetry={onRetry} />
      ) : reviews.length === 0 ? (
        <div className="flex flex-col items-center text-center py-10">
          <NoReviewsIllustration />
          <p className="mt-4 text-slate-500 text-[15px] max-w-xs">
            This property has no reviews yet.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
          {reviews.map((review) => (
            <div key={review.id} className="flex flex-col">
              <div className="flex items-center gap-3 mb-3">
                <div className="w-10 h-10 rounded-full bg-slate-200 flex items-center justify-center font-semibold text-slate-600 shrink-0">
                  {(review.tenant?.name || 'T')[0].toUpperCase()}
                </div>
                <div>
                  <h4 className="font-semibold text-slate-900 text-[15px]">
                    {review.tenant?.name || 'Reviewer'}
                  </h4>
                  <p className="text-xs font-semibold text-[#3F6652]">
                    {review.verification === 'VERIFIED' ? 'Verified rental' : 'Legacy review · Unverified'}
                  </p>
                  <p className="text-xs text-slate-500">
                    {new Date(review.created_at).toLocaleDateString(undefined, {
                      month: 'long',
                      year: 'numeric',
                    })}
                  </p>
                </div>
              </div>
              <StarRow rating={review.rating} />
              <p className="text-slate-700 text-[15px] leading-relaxed line-clamp-4 mt-2">
                {review.comment == null ? 'No written comment was recorded.' : review.comment}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default ReviewsSection;