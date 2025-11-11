import axios from 'axios';

const apiClient = axios.create({
  baseURL: 'http://127.0.0.1:5001', // Flask APIのベースURL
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
  getResult(taskId) {
    return apiClient.get(`/result/${taskId}`);
  }
};
