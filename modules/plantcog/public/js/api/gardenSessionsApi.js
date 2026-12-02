window.gardenSessionsApi = {
  create(payload) {
    return GardenHttp.request('/api/v1/garden/sessions', { method: 'POST', body: payload });
  },
  get(sessionId) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}`);
  },
  getActivityPlan(sessionId, payload) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}/activity-plan`, {
      method: 'POST',
      body: payload || {}
    });
  },
  addEvent(sessionId, payload) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}/events`, {
      method: 'POST',
      body: payload
    });
  },
  scaffold(sessionId, payload) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}/scaffold`, {
      method: 'POST',
      body: payload
    });
  },
  complete(sessionId) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}/complete`, {
      method: 'POST',
      body: {}
    });
  }
};
