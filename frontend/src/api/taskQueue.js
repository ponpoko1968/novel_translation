import axios from 'axios';

const apiClient = axios.create({
  baseURL: `${window.location.protocol}//${window.location.hostname}:5001`, // Flask APIのベースURL（ブラウザの接続先ホストを使用）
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
  getPageTitle(url) {
    return apiClient.get('/get_title', { params: { url } });
  },
  enqueueTask(url, title) {
    return apiClient.post('/enqueue', { url, title });
  },
};
