import axios from 'axios';

const apiClient = axios.create({
  baseURL: '/api', // nginx経由でFlask APIへプロキシする（HTTPSのページから混在コンテンツにならないように同一オリジンにする）
  headers: {
    'Content-Type': 'application/json',
  },
});

export default {
  getTasks(params) {
    return apiClient.get('/queue/tasks', { params });
  },
  deleteTasks(taskIds) {
    return apiClient.delete('/queue/tasks', {
      data: { task_ids: taskIds }
    });
  },
  sendEpub(taskId) {
    return apiClient.post(`/send_epub/${taskId}`);
  },
  downloadEpub(taskId) {
    const url = `${apiClient.defaults.baseURL}/download_epub/${taskId}`;
    window.open(url, '_blank');
    return Promise.resolve();
  },
  downloadMarkdown(taskId) {
    const url = `${apiClient.defaults.baseURL}/download_md/${taskId}`;
    window.open(url, '_blank');
    return Promise.resolve();
  },
  getResult(taskId) {
    return apiClient.get(`/result/${taskId}`);
  },
  enqueueTask(url, title) {
    return apiClient.post('/enqueue', { url, title });
  },
};
