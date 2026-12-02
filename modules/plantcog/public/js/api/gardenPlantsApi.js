window.gardenPlantsApi = {
  get(plantId) {
    return GardenHttp.request(`/api/v1/garden/plants/${plantId}`);
  },
  listSessions(plantId) {
    return GardenHttp.request(`/api/v1/garden/plants/${plantId}/sessions`);
  },
  getNextHook(plantId) {
    return GardenHttp.request(`/api/v1/garden/plants/${plantId}/next-hook`);
  },
  updateNextHook(plantId, payload) {
    return GardenHttp.request(`/api/v1/garden/plants/${plantId}/next-hook`, {
      method: 'PATCH',
      body: payload || {}
    });
  },
  album(plantId) {
    return GardenHttp.request(`/api/v1/garden/plants/${plantId}/album`);
  }
};
