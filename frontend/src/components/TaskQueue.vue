<template>

  <!-- タスク追加フォーム -->
  <v-card class="mb-4" variant="outlined">
    <v-card-title>タスク追加</v-card-title>
    <v-card-text>
      <div style="display: flex; gap: 0.5em; align-items: flex-start;">
        <v-text-field
          v-model="newUrl"
          label="URL"
          prepend-inner-icon="mdi-format-title"
          clearable
          hide-details
          style="flex: 1;"
        />
        <v-btn
          @click="addTask"
          color="primary"
          :disabled="!newUrl"
          style="height: 56px;"
        >
          タスク追加
        </v-btn>
      </div>
    </v-card-text>
  </v-card>

       <div style="margin-bottom: 1em;">
        <v-text-field
          v-model="searchQuery"
          label="タイトル検索"
          prepend-inner-icon="mdi-magnify"
          clearable
          hide-details
          style="margin-bottom: 1em;"
        />
    </div>
    <div style="display: flex; align-items: center;">
      <h2 style="margin-right: 1em;">Task一覧</h2>
      <v-btn icon @click="fetchTasks" :disabled="loading">
        <v-icon>mdi-refresh</v-icon>
      </v-btn>
      <v-btn v-if="selectedTaskIds.length > 0" color="error" style="margin-left: 1em;" @click="deleteSelectedTasks">
        <v-icon>mdi-delete</v-icon>
        選択削除
      </v-btn>
    </div>

    <div>
      <div style="margin-bottom: 1em; display: flex; gap: 1em; align-items: center;">
        <span v-for="status in statusOptions" :key="status">
          <v-checkbox
            v-model="selectedStatus"
            :value="status"
            :label="statusLabels[status]"
            color="primary"
            hide-details
            dense
            style="margin: 0;"
          />
        </span>
      </div>

      <div v-if="totalPages > 1" style="margin-bottom: 1em;">
        <v-pagination
          v-model="currentPage"
          :length="totalPages"
          :total-visible="7"
          :disabled="loading"
        />
      </div>

      <v-card class="mb-4" v-for="task in tasks" :key="task.id" outlined>
        <v-card-title style="display: flex; align-items: center;">
          <v-checkbox v-model="selectedTaskIds" :value="task.task_id" style="margin-right: 1em;" />
          <div v-if="task.status === 200" >
            <router-link :to="{ name: 'ReadResult', params: { taskId: task.task_id } }">
              <div v-if="task.title == null" >
                {{ task.url }}
              </div>
              <div v-else>
                {{ task.title }}
              </div>
            </router-link>
          </div>
          <div v-else>
           <div v-if="task.title == null" >
             {{ task.url }}
           </div>
           <div v-else>
             {{ task.title }}
           </div>
         </div>
         <div v-if="task.url">
           <a :href="task.url" target="_blank" rel="noopener noreferrer">
             <v-icon>mdi-book-open-variant</v-icon>
           </a>
         </div>
        </v-card-title>
        <v-card-subtitle :style="{ fontSize: '20px' }">
          {{ task.author }}
        </v-card-subtitle>
        <div v-if="task.synopsis">
          <p :style="{ fontSize: '20px' }">{{ task.synopsis }}</p>
        </div>
        <div v-if="task.synopsis">
          <p :style="{ fontSize: '20px' }">{{ task.url }}</p>
        </div>

        <v-chip  :color="statusColors[task.status]" :prepend-icon="statusIcons[task.status]"
                 size="large" density="comfortable">{{ statusLabels[task.status] }}
        </v-chip>

        <v-card-text>
          <div v-if="task.status === 100 && task.total > 0">
            <v-progress-linear
              :model-value="(task.progress / task.total) * 100"
              height="20"
              color="primary"
              striped
              >
              <template v-slot:default>
                {{ Math.round((task.progress / task.total) * 100) }}%
              </template>
            </v-progress-linear>
          </div>
          <div> {{ task.translated_synopsis }}</div>
          <div v-if="task.status === 100">({{ task.total }})</div>
          <div v-if="task.updated_at" style="color: #666; font-size: 0.9em; margin-top: 0.5em;">
            更新日時: {{ formatDate(task.updated_at) }}
          </div>
          <div v-if="task.status === 200" style="margin-top: 0.5em; display: flex; gap: 0.5em;">
            <v-btn @click="sendEpub(task.task_id)" color="primary" size="small">
              EPUB送信
            </v-btn>
            <v-btn @click="downloadEpub(task.task_id)" color="success" size="small">
              EPUBダウンロード
            </v-btn>
            <v-btn @click="downloadMarkdown(task.task_id)" color="info" size="small">
              Markdownダウンロード
            </v-btn>
            <v-btn @click="copySummary(task)" color="secondary" size="small" prepend-icon="mdi-content-copy">
              サマリーをコピー
            </v-btn>
          </div>

        </v-card-text>
      </v-card>

      <div v-if="!loading && tasks.length === 0" style="color: #666; margin: 1em 0;">
        該当するタスクはありません
      </div>

      <div v-if="totalPages > 1" style="display: flex; flex-direction: column; align-items: center;">
        <v-pagination
          v-model="currentPage"
          :length="totalPages"
          :total-visible="7"
          :disabled="loading"
          @update:model-value="scrollToTop"
        />
      </div>
      <div v-if="total > 0" style="text-align: center; color: #666; font-size: 0.9em; margin-bottom: 1em;">
        {{ rangeStart }}〜{{ rangeEnd }}件 / 全{{ total }}件
      </div>
    </div>

    <!-- Toast メッセージ -->
    <v-snackbar
      v-model="showToast"
      :timeout="3000"
      :color="toastColor"
      top
      right
    >
      {{ toastMessage }}
      <template v-slot:actions>
        <v-btn
          color="white"
          variant="text"
          @click="showToast = false"
        >
          閉じる
        </v-btn>
      </template>
    </v-snackbar>
</template>
<script>
import taskQueueApi from '@/api/taskQueue';
import { taskQueueStore } from '@/stores/taskQueueStore';

export default {
  setup() {
    const store = taskQueueStore();
    return { store };
  },
  data() {
    return {
      tasks: [],
      total: 0,
      perPage: 20,
      searchTimer: null,
      // 古いリクエストの応答で表示が上書きされないよう、リクエストに連番を振る
      requestSeq: 0,
      loading: true,
      error: null,
      statusOptions: [0, 100, 200, 500],
      statusLabels: {
        0: '未開始',
        100: '進行中',
        200: '完了',
        500: 'エラー',
      },
      statusColors: {
        0: 'grey',
        100: 'blue',
        200: 'green',
        500: 'red',
      },
      statusIcons: {
        0: 'mdi-clock-outline',
        100: 'mdi-progress-clock',
        200: 'mdi-check-circle-outline',
        500: 'mdi-alert-circle-outline',
      },
      newUrl: '',
      showToast: false,
      toastMessage: '',
      toastColor: 'success',
    };
  },
  computed: {
    totalPages() {
      return Math.max(1, Math.ceil(this.total / this.perPage));
    },
    rangeStart() {
      return (this.currentPage - 1) * this.perPage + 1;
    },
    rangeEnd() {
      return Math.min(this.currentPage * this.perPage, this.total);
    },
    currentPage: {
      get() {
        return this.store.currentPage;
      },
      set(val) {
        this.store.currentPage = val;
      }
    },
    searchQuery: {
      get() {
        return this.store.searchQuery;
      },
      set(val) {
        this.store.searchQuery = val ?? '';
      }
    },
    selectedTaskIds: {
      get() {
        return this.store.selectedTaskIds;
      },
      set(val) {
        this.store.selectedTaskIds = val;
      }
    },
    selectedStatus: {
      get() {
        return this.store.selectedStatus;
      },
      set(val) {
        this.store.selectedStatus = val;
      }
    },
  },
  watch: {
    currentPage() {
      this.fetchTasks();
    },
    selectedStatus() {
      this.resetPageAndFetch();
    },
    searchQuery() {
      // 入力のたびにリクエストしないよう少し待ってから検索する
      clearTimeout(this.searchTimer);
      this.searchTimer = setTimeout(() => this.resetPageAndFetch(), 300);
    },
  },
  created() {
    this.fetchTasks();
  },
  mounted() {
    document.addEventListener('visibilitychange', this.onVisibilityChange);
  },
  beforeUnmount() {
    clearTimeout(this.searchTimer);
    document.removeEventListener('visibilitychange', this.onVisibilityChange);
  },
  methods: {
    // ブラウザのタブがアクティブになったら、更新ボタンと同じ再取得を行う
    onVisibilityChange() {
      if (document.visibilityState === 'visible' && !this.loading) {
        this.fetchTasks();
      }
    },
     async sendEpub(taskId) {
      try {
        this.loading = true;
        await taskQueueApi.sendEpub(taskId);
        alert('EPUB送信が完了しました');
      } catch (err) {
        alert('EPUB送信に失敗しました: ' + err.message);
      } finally {
        this.loading = false;
      }
    },
    async fetchTasks() {
      const seq = ++this.requestSeq;
      const params = { page: this.currentPage };
      if (this.selectedStatus.length) {
        params.status = this.selectedStatus.join(',');
      }
      if (this.searchQuery && this.searchQuery.trim()) {
        params.q = this.searchQuery.trim();
      }
      try {
        this.loading = true;
        const response = await taskQueueApi.getTasks(params);
        if (seq !== this.requestSeq) return;
        const { tasks, total, per_page } = response.data;
        this.tasks = tasks;
        this.total = total;
        this.perPage = per_page;
        // 削除などで現在ページが範囲外になった場合は最終ページへ移動する
        if (this.tasks.length === 0 && this.total > 0 && this.currentPage > this.totalPages) {
          this.currentPage = this.totalPages;
        }
      } catch (err) {
        if (seq !== this.requestSeq) return;
        this.error = err.message;
        this.showToastMessage('タスク一覧の取得に失敗しました: ' + err.message, 'error');
      } finally {
        if (seq === this.requestSeq) {
          this.loading = false;
        }
      }
    },
    resetPageAndFetch() {
      if (this.currentPage !== 1) {
        // currentPage の watcher から再取得される
        this.currentPage = 1;
      } else {
        this.fetchTasks();
      }
    },
    scrollToTop() {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    },
    async deleteSelectedTasks() {
      if (!this.selectedTaskIds.length) return;
      this.loading = true;
      try {
        await taskQueueApi.deleteTasks(this.selectedTaskIds);
        await this.fetchTasks();
        this.selectedTaskIds = [];
      } catch (err) {
        this.showToastMessage('削除に失敗しました: ' + err.message, 'error');
      } finally {
        this.loading = false;
      }
    },
    async sendEpub(taskId) {
      try {
        this.loading = true;
        await taskQueueApi.sendEpub(taskId);
        this.showToastMessage('EPUB送信が完了しました', 'success');
      } catch (err) {
        this.showToastMessage('EPUB送信に失敗しました: ' + err.message, 'error');
      } finally {
        this.loading = false;
      }
    },
    async downloadEpub(taskId) {
      try {
        this.loading = true;
        await taskQueueApi.downloadEpub(taskId);
        this.showToastMessage('EPUBダウンロードを開始しました', 'success');
      } catch (err) {
        this.showToastMessage('EPUBダウンロードに失敗しました: ' + err.message, 'error');
      } finally {
        this.loading = false;
      }
    },
    async downloadMarkdown(taskId) {
      try {
        this.loading = true;
        await taskQueueApi.downloadMarkdown(taskId);
        this.showToastMessage('Markdownダウンロードを開始しました', 'success');
      } catch (err) {
        this.showToastMessage('Markdownダウンロードに失敗しました: ' + err.message, 'error');
      } finally {
        this.loading = false;
      }
    },
    buildSummaryMarkdown(task) {
      // 未設定の項目は出力しない
      const sections = [];
      sections.push(`${task.title || '(タイトルなし)'}`);
      if (task.author) sections.push(`**著者:** ${task.author}`);
      if (task.synopsis) sections.push(`## あらすじ\n\n${task.synopsis.trim()}`);
      if (task.translated_synopsis) sections.push(`## あらすじ（日本語）\n\n${task.translated_synopsis.trim()}`);
      if (task.url) sections.push(`## URL\n\n<${task.url}>`);
      return sections.join('\n\n') + '\n';
    },
    async writeClipboard(text) {
      // Clipboard APIはHTTPSなどのセキュアコンテキストでのみ使えるため、使えない場合はexecCommandで代替する
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return;
      }
      const textarea = document.createElement('textarea');
      textarea.value = text;
      textarea.setAttribute('readonly', '');
      textarea.style.position = 'fixed';
      textarea.style.opacity = '0';
      document.body.appendChild(textarea);
      textarea.select();
      try {
        if (!document.execCommand('copy')) {
          throw new Error('コピーコマンドが失敗しました');
        }
      } finally {
        document.body.removeChild(textarea);
      }
    },
    async copySummary(task) {
      try {
        await this.writeClipboard(this.buildSummaryMarkdown(task));
        this.showToastMessage('サマリーをクリップボードにコピーしました', 'success');
      } catch (err) {
        this.showToastMessage('サマリーのコピーに失敗しました: ' + err.message, 'error');
      }
    },
    async addTask() {
      console.log('newUrl:'+ this.newUrl);
      if (!this.newUrl) return;
      try {
        await taskQueueApi.enqueueTask(this.newUrl, '');
        this.showToastMessage('タスクを追加しました', 'success');
        this.newUrl = '';
        // 新しいタスクは先頭ページに表示される
        this.resetPageAndFetch();
      } catch (err) {
        this.showToastMessage('タスク追加に失敗しました: ' + err.message, 'error');
      }
    },
    showToastMessage(message, color = 'success') {
      this.toastMessage = message;
      this.toastColor = color;
      this.showToast = true;
    },
    formatDate(dateString) {
      if (!dateString) return '';

      // UTC時刻として解釈し、ローカルタイムゾーンに変換
      const date = new Date(dateString + (dateString.endsWith('Z') ? '' : 'Z'));

      return date.toLocaleString('ja-JP', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone
      });
    },
  },
  name: 'TaskQueue',
};
</script>
