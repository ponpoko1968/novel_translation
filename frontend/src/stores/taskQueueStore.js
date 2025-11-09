import { defineStore } from 'pinia';

export const taskQueueStore = defineStore('taskQueue', {
  state: () => ({
    selectedTaskIds: [],
    selectedStatus: [],
  }),
});
