import PropertyPhoto from '../PropertyPhoto';
import ModalDialog from '../ModalDialog';
import { X, ChevronLeft, ChevronRight } from 'lucide-react';

const ImageGalleryModal = ({ images, currentIndex, setCurrentIndex, onClose }) => {
  const goPrev = () =>
    setCurrentIndex((prev) => (prev === 0 ? images.length - 1 : prev - 1));
  const goNext = () =>
    setCurrentIndex((prev) => (prev === images.length - 1 ? 0 : prev + 1));

  const handleKeyDown = (event) => {
    if (event.key === 'ArrowLeft') { event.preventDefault(); goPrev(); }
    if (event.key === 'ArrowRight') { event.preventDefault(); goNext(); }
  };

  if (!images || images.length === 0) return null;

  return (
    <ModalDialog label="Property image gallery" onClose={onClose} onKeyDown={handleKeyDown}
      className="fixed inset-0 m-0 w-screen h-screen max-w-none max-h-none bg-black/95 backdrop:bg-black/95">
      <div className="relative flex h-full w-full flex-col items-center justify-center">
      {/* Header */}
      <div className="absolute top-0 w-full p-4 flex justify-between items-center text-white z-10">
        <div className="font-medium text-sm tabular-nums" aria-live="polite">
          {currentIndex + 1} / {images.length}
        </div>
        <button
          onClick={onClose}
          aria-label="Close gallery"
          className="hover:bg-white/10 focus:bg-white/10 focus:outline-none focus:ring-2 focus:ring-white/60 p-2 rounded-full transition-colors"
        >
          <X className="w-6 h-6" />
        </button>
      </div>

      {/* Prev / Next */}
      {images.length > 1 && (
        <>
          <button
            onClick={goPrev}
            aria-label="Previous image"
            className="absolute left-4 md:left-8 hover:bg-white/10 focus:bg-white/10 focus:outline-none focus:ring-2 focus:ring-white/60 text-white p-3 rounded-full transition-colors z-10"
          >
            <ChevronLeft className="w-8 h-8" strokeWidth={1.5} />
          </button>
          <button
            onClick={goNext}
            aria-label="Next image"
            className="absolute right-4 md:right-8 hover:bg-white/10 focus:bg-white/10 focus:outline-none focus:ring-2 focus:ring-white/60 text-white p-3 rounded-full transition-colors z-10"
          >
            <ChevronRight className="w-8 h-8" strokeWidth={1.5} />
          </button>
        </>
      )}

      {/* Active image — keyed on index so it re-triggers the fade on every change */}
      <PropertyPhoto
        eager
        key={currentIndex}
        src={images[currentIndex].image_url}
        alt={`Property photo ${currentIndex + 1} of ${images.length}`}
        className="max-w-full max-h-[75vh] min-h-24 object-contain select-none animate-in fade-in duration-300"
      />

      {/* Thumbnail strip */}
      {images.length > 1 && (
        <div className="absolute bottom-0 w-full overflow-x-auto px-4 pb-5 pt-3">
          <div className="flex gap-2 justify-center min-w-max mx-auto">
            {images.map((img, index) => (
              <button
                key={img.id ?? index}
                onClick={() => setCurrentIndex(index)}
                aria-label={`Go to image ${index + 1}`}
                aria-current={index === currentIndex}
                className={`w-14 h-14 rounded-lg overflow-hidden shrink-0 transition-all focus:outline-none focus:ring-2 focus:ring-white/70 ${
                  index === currentIndex
                    ? 'ring-2 ring-white opacity-100'
                    : 'opacity-50 hover:opacity-80'
                }`}
              >
                <PropertyPhoto
                  src={img.image_url}
                  alt=""
                  className="w-full h-full object-cover"
                />
              </button>
            ))}
          </div>
        </div>
      )}
      </div>
    </ModalDialog>
  );
};

export default ImageGalleryModal;