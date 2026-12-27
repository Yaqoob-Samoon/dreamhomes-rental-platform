export default function LoadError({ message, onRetry }) {
  return (
    <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-5 text-sm text-red-900">
      <p>{message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry}
          className="mt-3 rounded-lg border border-red-300 bg-white px-4 py-2 font-semibold hover:bg-red-100 focus-visible:ring-2 focus-visible:ring-red-600">
          Try again
        </button>
      )}
    </div>
  );
}
