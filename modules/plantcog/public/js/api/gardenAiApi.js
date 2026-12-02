window.gardenAiApi = {
  comparePhotos(payload) {
    return GardenHttp.request('/api/v1/garden/ai/compare-photos', {
      method: 'POST',
      body: payload
    });
  },
  identifyPlant(payload) {
    return GardenHttp.request('/api/v1/garden/ai/identify-plant', {
      method: 'POST',
      body: payload
    });
  },
  confirmObservation(candidateId, payload) {
    return GardenHttp.request(`/api/v1/garden/observations/${candidateId}/confirm`, {
      method: 'POST',
      body: payload
    });
  }
};
