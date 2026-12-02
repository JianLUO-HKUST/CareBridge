window.gardenPhotosApi = {
  upload({ file, plant_id, activity_id, purpose, captured_at }) {
    const form = new FormData();
    form.append('file', file);
    if (plant_id) form.append('plant_id', plant_id);
    if (activity_id) form.append('activity_id', activity_id);
    if (purpose) form.append('purpose', purpose);
    if (captured_at) form.append('captured_at', captured_at);
    return GardenHttp.request('/api/v1/garden/photos', { method: 'POST', body: form });
  },
  get(photoId) {
    return GardenHttp.request(`/api/v1/garden/photos/${photoId}`);
  }
};
