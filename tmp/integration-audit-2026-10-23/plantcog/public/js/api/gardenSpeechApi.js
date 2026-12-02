window.gardenSpeechApi = {
  iat(audioBase64) {
    return GardenHttp.request('/api/v1/garden/speech/iat', {
      method: 'POST',
      body: { audio_base64: audioBase64, format: 'raw', sample_rate: 16000 }
    });
  }
};
