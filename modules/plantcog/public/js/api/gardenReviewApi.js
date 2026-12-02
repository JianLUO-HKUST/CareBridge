window.gardenReviewApi = {
  getReview(sessionId) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}/review`);
  },
  confirm(sessionId, payload) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}/review/confirm`, {
      method: 'POST',
      body: payload
    });
  },
  saveNextHook(sessionId, payload) {
    return GardenHttp.request(`/api/v1/garden/sessions/${sessionId}/next-hook`, {
      method: 'POST',
      body: payload || {}
    });
  }
};
