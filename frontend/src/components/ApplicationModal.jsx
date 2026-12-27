import { useRef, useState, useEffect } from 'react';
import { X, Calendar, Users, MessageSquare, Loader2 } from 'lucide-react';
import api from '../api';

import { useNavigate } from 'react-router-dom';
import { karachiDate, requestError } from '../workflows';

const ApplicationModal = ({ isOpen, onClose, propertyId, propertyTitle }) => {
  const navigate = useNavigate();
  const pending = useRef(false);
  const [formData, setFormData] = useState({
    move_in_date: '',
    occupants: 1,
    message: ''
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    element.showModal();
    return () => element.close();
  }, [isOpen]);

  if (!isOpen) return null;

  const handleChange = (e) => {
    setFormData({ ...formData, [e.target.name]: e.target.value });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (pending.current) return;
    pending.current = true;
    setLoading(true);
    setError('');

    try {
      await api.post(`/applications/${propertyId}`, {
        move_in_date: formData.move_in_date + "T00:00:00",
        occupants: parseInt(formData.occupants),
        message: formData.message
      });
      navigate('/dashboard?tab=applications&property=' + propertyId);
    } catch (err) {
      if ([404, 409].includes(err.response?.status)) {
        navigate('/dashboard?tab=applications&property=' + propertyId, { state: { error: requestError(err) } });
      } else {
        pending.current = false;
        setError(requestError(err));
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <dialog ref={dialog} aria-label="Apply for rental"
      onCancel={event => { event.preventDefault(); if (!loading) onClose(); }}
      className="m-auto rounded-3xl w-[92vw] max-w-lg backdrop:bg-gray-900/60">
      <div className="bg-white rounded-3xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto animate-in fade-in zoom-in duration-300">
        
        {/* Header */}
        <div className="bg-gradient-to-r from-blue-600 to-indigo-600 px-6 py-4 flex justify-between items-center">
          <h3 className="text-xl font-bold text-white">Apply for Rental</h3>
          <button 
            onClick={onClose} disabled={loading} aria-label="Close application"
            className="text-white/80 hover:text-white hover:bg-white/20 p-1.5 rounded-full transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="p-6 md:p-8">
          <p className="text-gray-600 mb-6 text-sm">
            You are applying for <span className="font-bold text-gray-900">{propertyTitle}</span>. Please fill out the details below.
          </p>

          {error && <p role="alert" className="p-4 rounded-xl mb-6 text-sm bg-red-50 text-red-700">{error}</p>}

          <form onSubmit={handleSubmit} className="space-y-5">
            {/* Move-in Date */}
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-1.5">Expected Move-in Date</label>
              <div className="relative">
                <Calendar className="absolute left-3 top-3 w-5 h-5 text-gray-400" />
                <input 
                  type="date" 
                  name="move_in_date" min={karachiDate()} aria-label="Expected move-in date"
                  required
                  value={formData.move_in_date}
                  onChange={handleChange}
                  className="w-full pl-10 pr-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl focus:ring-2 focus:ring-blue-600/20 focus:border-blue-600 transition"
                />
              </div>
            </div>

            {/* Occupants */}
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-1.5">Number of Occupants</label>
              <div className="relative">
                <Users className="absolute left-3 top-3 w-5 h-5 text-gray-400" />
                <input 
                  type="number" 
                  name="occupants" aria-label="Number of occupants"
                  min="1"
                  max="15"
                  required
                  value={formData.occupants}
                  onChange={handleChange}
                  className="w-full pl-10 pr-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl focus:ring-2 focus:ring-blue-600/20 focus:border-blue-600 transition"
                />
              </div>
            </div>

            {/* Message */}
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-1.5">Message to Landlord (Optional)</label>
              <div className="relative">
                <MessageSquare className="absolute left-3 top-3 w-5 h-5 text-gray-400" />
                <textarea 
                  name="message" aria-label="Message to landlord"
                  rows="3"
                  value={formData.message}
                  onChange={handleChange}
                  placeholder="Introduce yourself or ask a question..."
                  className="w-full pl-10 pr-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl focus:ring-2 focus:ring-blue-600/20 focus:border-blue-600 transition resize-none"
                ></textarea>
              </div>
            </div>

            {/* Action Buttons */}
            <div className="flex gap-3 pt-4">
              <button 
                type="button" 
                onClick={onClose} disabled={loading}
                className="w-1/3 px-4 py-3 text-gray-700 font-semibold bg-gray-100 hover:bg-gray-200 rounded-xl transition"
              >
                Cancel
              </button>
              <button 
                type="submit" 
                disabled={loading}
                className="w-2/3 px-4 py-3 text-white font-semibold bg-blue-600 hover:bg-blue-700 rounded-xl shadow-lg hover:shadow-blue-600/30 transition flex items-center justify-center gap-2 disabled:opacity-70 disabled:cursor-not-allowed"
              >
                {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : 'Submit Application'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </dialog>
  );
};

export default ApplicationModal;