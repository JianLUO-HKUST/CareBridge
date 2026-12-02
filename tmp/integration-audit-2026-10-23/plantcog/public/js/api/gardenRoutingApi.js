window.gardenRoutingApi = {
  routeTask(sessionId, payload) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}/route/task`, {
      method: 'POST',
      body: payload || {}
    });
  },
  routeHandover(sessionId, payload) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}/route/handover`, {
      method: 'POST',
      body: payload || {}
    });
  },
  exportBundle() {
    return GardenHttp.request('/api/v1/garden/integration/export');
  },
  sessionDownstream(sessionId) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}/downstream`);
  }
};
