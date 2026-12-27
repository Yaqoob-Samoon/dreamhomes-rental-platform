import { useEffect, useState } from 'react';
import { createLatestRequest } from '../requests';

export default function useLatestRequest() {
  const [request] = useState(createLatestRequest);
  useEffect(() => () => request.cancel(), [request]);
  return request;
}
