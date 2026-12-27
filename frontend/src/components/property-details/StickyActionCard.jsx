import { useState, useEffect } from 'react';
import { FileText, MessageSquare, Sparkles, Loader2 } from 'lucide-react';
import api from '../../api';

const StickyActionCard = ({ property, onApply, onContact, applyLabel }) => {
  const isAvailable = property.status === 'PUBLISHED';
  
  const [aiPrediction, setAiPrediction] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const fetchPrediction = async () => {
      if (!property) return;
      
      setLoading(true);
      try {
        const payload = {
          city: property.city || 'Karachi',
          area: parseFloat(property.area) || 1000,
          bedrooms: parseInt(property.bedrooms) || 1,
          bathrooms: parseInt(property.bathrooms) || 1,
          furnished: Boolean(property.furnished),
          parking: Boolean(property.parking)
        };
        
        const res = await api.post('/properties/predict-rent', payload);
        setAiPrediction(res.data);
      } catch (error) {
        console.error("Failed to fetch AI prediction:", error?.response?.status);
      } finally {
        setLoading(false);
      }
    };

    fetchPrediction();
  }, [property]);

  return (
    <div className="order-1 lg:order-2 lg:col-span-1">
      <div className="lg:sticky lg:top-28 dh-panel p-5 sm:p-6">
        <div className="mb-6">
          <span className="text-2xl sm:text-3xl font-bold text-[#1c2c22] tracking-tight">
            PKR {property.rent.toLocaleString()}
          </span>
          <span className="text-[#4d5d52] font-medium text-sm ml-1">/ month</span>
        </div>

        <div className="space-y-3 mb-6">
          <button
            onClick={onApply}
            disabled={!isAvailable || Boolean(applyLabel)}
            className={`w-full py-3.5 px-4 rounded-xl font-medium flex items-center justify-center gap-2 transition-all duration-200 text-sm ${
              isAvailable && !applyLabel
                ? 'bg-[#1c2c22] text-white hover:bg-[#2c6545] shadow-sm active:scale-[0.98]'
                : 'bg-[#f7f8f5] text-[#829083] border border-[#dce2d9] cursor-not-allowed'
            }`}
          >
            <FileText className="w-4 h-4" />
            {applyLabel || (isAvailable ? 'Apply for this property' : 'Not Available')}
          </button>

          <button
            onClick={onContact}
            disabled={!isAvailable}
            className={`w-full py-3.5 px-4 rounded-xl font-medium flex items-center justify-center gap-2 border transition-all duration-200 text-sm ${
              isAvailable
                ? 'border-[#dce2d9] text-[#1c2c22] hover:bg-[#f7f8f5] active:scale-[0.98]'
                : 'border-[#dce2d9]/50 text-[#829083] bg-white cursor-not-allowed'
            }`}
          >
            <MessageSquare className="w-4 h-4" />
            Contact Landlord
          </button>
        </div>

        <div className="text-center">
          <p className="text-[#4d5d52] text-xs font-medium mb-4">You won't be charged yet</p>
        </div>

        {/* AI Rent Estimate UI */}
        <div className="mt-8 p-5 bg-[#f7f8f5] rounded-2xl border border-[#dce2d9]">
          <div className="flex items-center gap-2 text-[#1c2c22] font-semibold mb-3 text-sm">
            <Sparkles className="w-4 h-4 text-[#2c6545]" /> AI Rent Estimate
          </div>
          
          {loading ? (
            <div className="flex items-center justify-center py-4">
              <Loader2 className="w-5 h-5 animate-spin text-[#2c6545]" />
            </div>
          ) : aiPrediction ? (
            <>
              <div className="flex justify-between items-center text-sm">
                <span className="text-[#4d5d52]">Estimated Rent</span>
                <span className="font-bold text-[#1c2c22]">PKR {aiPrediction.estimated_rent.toLocaleString()}</span>
              </div>
              
              <div className="mt-3 w-full bg-[#dce2d9] h-1.5 rounded-full overflow-hidden flex">
                <div 
                  className={`h-full rounded-full ${property.rent > aiPrediction.price_range_max ? 'bg-red-500' : 'bg-[#2c6545]'}`}
                  style={{ width: `${Math.min((property.rent / aiPrediction.price_range_max) * 100, 100)}%` }}
                ></div>
              </div>
              
              <p className="text-xs text-[#4d5d52] mt-3 leading-relaxed">
                Trained on synthetic listings, not a market valuation. Model range is PKR {aiPrediction.price_range_min.toLocaleString()} to PKR {aiPrediction.price_range_max.toLocaleString()}.
              </p>
            </>
          ) : (
            <p className="text-xs text-[#4d5d52]">AI Model is currently unavailable.</p>
          )}
        </div>
      </div>
    </div>
  );
};

export default StickyActionCard;