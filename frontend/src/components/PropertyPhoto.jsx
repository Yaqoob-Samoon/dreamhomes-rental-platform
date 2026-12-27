import { useState } from 'react';
import { Building2 } from 'lucide-react';

// Always display the listing's actual image. Missing/broken URLs get a neutral
// placeholder rather than a stock photo that could misrepresent the property.
export default function PropertyPhoto({ src, alt, className = '', eager = false }) {
  const [failed, setFailed] = useState(null);
  if (!src || failed === src) {
    return (
      <span className={`dh-photo-placeholder flex flex-col items-center justify-center gap-2 ${className}`}>
        <Building2 aria-hidden="true" className="w-9 h-9 opacity-60" strokeWidth={1.5} />
        <span className="text-xs font-medium">Photo unavailable</span>
      </span>
    );
  }
  return <img src={src} alt={alt} loading={eager ? 'eager' : 'lazy'}
    decoding="async" className={className} onError={() => setFailed(src)} />;
}
