export const EMPTY_PROPERTY_FILTERS = Object.freeze({
  city: '', property_type: '', bedrooms: '', min_rent: '', max_rent: '',
});

// Keep the legacy API value for bungalows; correct only the displayed label.
export const PROPERTY_TYPES = Object.freeze([
  'Apartment', 'House', 'Banglow', 'Villa', 'Studio', 'Room', 'Commercial',
]);

export const propertyTypeLabel = value => value === 'Banglow' ? 'Bungalow' : value;
