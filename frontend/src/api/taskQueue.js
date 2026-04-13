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
    window.open(`/api/download_epub/${taskId}`, '_blank');
    return Promise.resolve();
  },
  downloadMarkdown(taskId) {
    window.open(`/api/download_md/${taskId}`, '_blank');
    return Promise.resolve();
  },
  getResult(taskId) {
    return apiClient.get(`/result/${taskId}`);
  }
};
