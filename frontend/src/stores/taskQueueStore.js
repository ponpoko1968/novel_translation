import { defineStore } from 'pinia';

export const taskQueueStore = defineStore('taskQueue', {
  state: () => ({
    selectedTaskIds: [],
    selectedStatus: [],
    // 詳細画面から戻ったときに同じページ・検索条件を表示するため保持する
    currentPage: 1,
    searchQuery: '',
  }),
});
