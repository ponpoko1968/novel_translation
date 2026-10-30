<template>
  <v-container fluid class="read-result-container">
    <v-row>
      <v-col cols="12" class="text-center mb-4">
        <v-btn :to="'/queue'" color="secondary" class="mr-2">
          <v-icon icon="mdi-format-list-bulleted" class="mr-1" />
          キュー一覧
        </v-btn>
        <v-btn @click="showHelp = !showHelp" variant="outlined" size="small" class="mr-2">
          <v-icon icon="mdi-help-circle" class="mr-1" />
          操作方法
        </v-btn>
        <!-- フォントサイズ調整 -->
        <v-btn-group variant="outlined" size="small">
          <v-btn @click="decreaseFontSize" :disabled="fontSize <= 12">
            <v-icon>mdi-format-font-size-decrease</v-icon>
          </v-btn>
          <v-btn disabled class="px-2" style="min-width: 60px;">
            {{ fontSize }}px
          </v-btn>
          <v-btn @click="increaseFontSize" :disabled="fontSize >= 32">
            <v-icon>mdi-format-font-size-increase</v-icon>
          </v-btn>
        </v-btn-group>
        <v-btn @click="enterFullscreen" variant="outlined" size="small" class="ml-2" :disabled="!result || loading">
          <v-icon icon="mdi-fullscreen" class="mr-1" />
          全画面
        </v-btn>
      </v-col>
    </v-row>

    <!-- ヘルプ表示 -->
    <v-row v-if="showHelp" justify="center" class="mb-4">
      <v-col cols="12" md="8">
        <v-alert type="info" variant="tonal">
          <div class="text-subtitle2 mb-2">
            <v-icon icon="mdi-keyboard" class="mr-1" />
            キーボード操作
          </div>
          <div class="text-body2">
            <strong>PageDown / →</strong>: 次のページ<br>
            <strong>PageUp / ←</strong>: 前のページ<br>
            <strong>Home</strong>: 最初のページ<br>
            <strong>End</strong>: 最後のページ<br>
            <strong>脚注番号にマウスオーバー</strong>: 原文を表示
          </div>
        </v-alert>
      </v-col>
    </v-row>

    <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-4" />
    <v-alert v-if="error" type="error" class="mb-4">{{ error }}</v-alert>

    <div v-if="result && !loading">
      <!-- タイトル表示 -->
      <v-row justify="center" class="mb-4">
        <v-col cols="12" md="10" lg="8" class="text-center">
          <h1 class="text-h4 font-weight-bold mb-2">{{ result.title }}</h1>
          <div class="text-subtitle1 text-medium-emphasis">
            <v-icon icon="mdi-account" class="mr-1" />
            {{ result.author }}
          </div>
          <div class="text-caption text-medium-emphasis mt-1">
            <v-icon icon="mdi-calendar" class="mr-1" />
            {{ formatDate(result.created_at) }}
          </div>
        </v-col>
      </v-row>

      <!-- 縦書きテキスト表示 -->
      <v-row justify="center">
        <v-col cols="12" md="10" lg="8" class="text-display-container" :class="{ 'is-fullscreen': isFullscreen }">
          <!-- 全画面モード終了ボタン -->
          <v-btn
            v-if="isFullscreen"
            class="fullscreen-exit-button"
            icon
            size="small"
            variant="tonal"
            @click="exitFullscreen()"
          >
            <v-icon>mdi-fullscreen-exit</v-icon>
          </v-btn>

          <!-- 次のページボタン -->
          <v-btn 
            class="nav-button nav-button-prev"
            icon
            size="large"
            color="primary"
            elevation="2"
            @click="nextPage"
            :disabled="loading"
          >
            <v-icon>mdi-chevron-left</v-icon>
          </v-btn>

          <v-card class="vertical-text-container" elevation="2">
            <v-card-text class="pa-3 vertical-text-card-text">
              <div class="vertical-text-wrapper" @scroll="onWrapperScroll">
                <div 
                  class="vertical-text" 
                  ref="verticalText"
                  :style="{ fontSize: fontSize + 'px' }"
                  v-html="formattedText"
                ></div>
              </div>
            </v-card-text>
          </v-card>

          <!-- 前のページボタン -->
          <v-btn 
            class="nav-button nav-button-next"
            icon
            size="large"
            color="primary"
            elevation="2"
            @click="previousPage"
            :disabled="loading"
          >
            <v-icon>mdi-chevron-right</v-icon>
          </v-btn>
        </v-col>
      </v-row>

      <!-- ツールチップ表示用 -->
      <v-tooltip
        v-model="showTooltip"
        :text="tooltipText"
        location="top"
        :activator="tooltipActivator"
        max-width="400"
        class="footnote-tooltip"
      >
      </v-tooltip>
    </div>
  </v-container>
</template>

<script>
import taskQueueApi from '@/api/taskQueue';


export default {
  name: 'ReadResult',
  props: {
    taskId: {
      type: String,
      required: true
    }
  },
  data() {
    return {
      result: null,
      loading: true,
      error: null,
      footnotes: [],
      showTooltip: false,
      tooltipText: '',
      tooltipActivator: null,
      showHelp: false,
      isFullscreen: false,
      fontSize: 18 // デフォルトフォントサイズ
    };
  },
  computed: {
    formattedText() {
      if (!this.result || !this.result.translations) return '';
      
      let text = '';
      this.footnotes = []; // 脚注をリセット
      
      this.result.translations.forEach((item, index) => {
        if (item.translation) {
          // 脚注番号を追加
          const footnoteNumber = index + 1;
          
          // 段落の開始に脚注番号を追加
          text += `<span class="footnote-ref" data-footnote-index="${index}">[${footnoteNumber}]</span>`;
          
          // \n\nで改行に変換し、2桁までの数字を縦中横に変換
          let processedText = item.translation
            .replace(/\n\n/g, '<br>')
            .replace(/\d{1,2}/g, '<span class="tcy">$&</span>');
          
          text += processedText;
          
          // 段落間の区切り
          if (index < this.result.translations.length - 1) {
            text += '<br><br>';
          }
          
          // 脚注配列に原文を追加
          this.footnotes.push(item.original);
        }
      });
      
      return text;
    }
  },
  mounted() {
    document.addEventListener('fullscreenchange', this.onFullscreenChange);
    document.addEventListener('webkitfullscreenchange', this.onFullscreenChange);
    // 本文表示部分のサイズが変わったら（全画面の切り替え・ウィンドウサイズ変更等）読んでいた位置に戻す
    this.readingPosition = { anchor: null, holdUntil: 0, scrollTimer: null, observedWrapper: null };
    this.wrapperResizeObserver = new ResizeObserver(() => {
      if (this.readingPosition.anchor) {
        this.restoreReadingAnchor(this.readingPosition.anchor);
      }
    });
  },
  beforeUnmount() {
    document.removeEventListener('fullscreenchange', this.onFullscreenChange);
    document.removeEventListener('webkitfullscreenchange', this.onFullscreenChange);
    document.body.style.overflow = '';
    this.wrapperResizeObserver.disconnect();
    clearTimeout(this.readingPosition.scrollTimer);
  },
  updated() {
    // 本文が描画されたらサイズ変更の監視を開始する
    const wrapper = this.$refs.verticalText?.parentElement || null;
    if (wrapper !== this.readingPosition.observedWrapper) {
      this.wrapperResizeObserver.disconnect();
      if (wrapper) {
        this.wrapperResizeObserver.observe(wrapper);
      }
      this.readingPosition.observedWrapper = wrapper;
    }
  },
  async created() {
    await this.fetchResult();
    this.updatePageTitle();
    this.$nextTick(() => {
      this.setupFootnoteEvents();
      this.setupKeyboardNavigation();
      this.scrollToStart();
    });
  },
  methods: {
    async fetchResult() {
      try {
        this.loading = true;
        this.error = null;
        const response = await taskQueueApi.getResult(this.taskId);
        this.result = response.data;
        
      } catch (err) {
        this.error = `翻訳結果の取得に失敗しました: ${err.message}`;
        console.error('Error fetching result:', err);
      } finally {
        this.loading = false;
      }
    },
    formatDate(dateString) {
      if (!dateString) return '';
      
      const date = new Date(dateString);
      return date.toLocaleDateString('ja-JP', {
        year: 'numeric',
        month: 'long',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
      });
    },
    updatePageTitle() {
      const title = this.result?.title ? `${this.result.title} - 翻訳結果` : '翻訳結果';
      document.title = title;
    },
    setupFootnoteEvents() {
      if (!this.$refs.verticalText) return;
      
      const footnoteRefs = this.$refs.verticalText.querySelectorAll('.footnote-ref');
      
      footnoteRefs.forEach(ref => {
        ref.addEventListener('mouseenter', (event) => {
          const footnoteIndex = parseInt(event.target.getAttribute('data-footnote-index'));
          if (footnoteIndex >= 0 && footnoteIndex < this.footnotes.length) {
            this.tooltipText = this.footnotes[footnoteIndex];
            this.tooltipActivator = event.target;
            this.showTooltip = true;
          }
        });
        
        ref.addEventListener('mouseleave', () => {
          this.showTooltip = false;
          this.tooltipText = '';
          this.tooltipActivator = null;
        });
      });
    },
    scrollToStart() {
      if (!this.$refs.verticalText) return;
      
      const wrapper = this.$refs.verticalText.parentElement;
      if (!wrapper) return;
      
      // テキストの先頭（左端）にスクロール
      wrapper.scrollTo({
        left: wrapper.scrollWidth,
        behavior: 'auto' // 即座にスクロール
      });
    },
    nextPage() {
      if (!this.$refs.verticalText) return;
      
      const wrapper = this.$refs.verticalText.parentElement;
      if (!wrapper) return;
      
      const scrollAmount = wrapper.clientWidth * 0.8;
      wrapper.scrollBy({
        left: -scrollAmount,
        behavior: 'smooth'
      });
    },
    previousPage() {
      if (!this.$refs.verticalText) return;
      
      const wrapper = this.$refs.verticalText.parentElement;
      if (!wrapper) return;
      
      const scrollAmount = wrapper.clientWidth * 0.8;
      wrapper.scrollBy({
        left: scrollAmount,
        behavior: 'smooth'
      });
    },
    setupKeyboardNavigation() {
      const handleKeydown = (event) => {
        if (!this.$refs.verticalText) return;
        
        const wrapper = this.$refs.verticalText.parentElement;
        if (!wrapper) return;

        const scrollAmount = wrapper.clientWidth * 0.95; // 画面幅の90%をスクロール

        switch (event.key) {
          case 'PageDown':
          case 'ArrowRight':
            event.preventDefault();
            wrapper.scrollBy({
              left: -scrollAmount,
              behavior: 'smooth'
            });
            break;
            
          case 'PageUp':
          case 'ArrowLeft':
            event.preventDefault();
            wrapper.scrollBy({
              left: scrollAmount,
              behavior: 'smooth'
            });
            break;
            
          case 'Home':
            event.preventDefault();
            wrapper.scrollTo({
              left: wrapper.scrollWidth,
              behavior: 'smooth'
            });
            break;
            
          case 'End':
            event.preventDefault();
            wrapper.scrollTo({
              left: 0,
              behavior: 'smooth'
            });
            break;

          case 'Escape':
            if (this.isFullscreen) {
              this.exitFullscreen();
            }
            break;
        }
      };
      
      // キーボードイベントリスナーを追加
      document.addEventListener('keydown', handleKeydown);
      
      // コンポーネント破棄時にイベントリスナーを削除
       this.$once('hook:beforeDestroy', () => {
        document.removeEventListener('keydown', handleKeydown);
      });

    },
    enterFullscreen() {
      // 本文表示部分を画面いっぱいに広げ、背後のページはスクロールさせない
      // ブラウザの全画面表示への切り替えは少し遅れて画面サイズが変わるため、しばらく位置を保持する
      this.holdReadingAnchor(this.captureReadingAnchor(), 1500);
      this.isFullscreen = true;
      document.body.style.overflow = 'hidden';
      // ブラウザの全画面表示にも切り替える（非対応のブラウザ（iPhoneのSafari等）では画面内の全画面表示のみ）
      const el = document.documentElement;
      const request = el.requestFullscreen || el.webkitRequestFullscreen;
      if (request) {
        Promise.resolve(request.call(el)).catch((err) => {
          console.warn('ブラウザの全画面表示に切り替えられませんでした:', err);
        });
      }
    },
    exitFullscreen(anchor = this.captureReadingAnchor()) {
      this.holdReadingAnchor(anchor, 1500);
      this.isFullscreen = false;
      document.body.style.overflow = '';
      const fullscreenElement = document.fullscreenElement || document.webkitFullscreenElement;
      if (fullscreenElement) {
        const exit = document.exitFullscreen || document.webkitExitFullscreen;
        Promise.resolve(exit.call(document)).catch(() => {});
      }
    },
    onFullscreenChange() {
      // Escキー等でブラウザの全画面表示が解除されたら全画面モードも終了する
      // この時点では既に画面サイズが変わっているため、直前にスクロールしていた位置を使う
      if (!(document.fullscreenElement || document.webkitFullscreenElement) && this.isFullscreen) {
        this.exitFullscreen(this.readingPosition.anchor || this.captureReadingAnchor());
      }
    },
    increaseFontSize() {
      if (this.fontSize < 32) {
        this.changeFontSize(this.fontSize + 2);
      }
    },
    decreaseFontSize() {
      if (this.fontSize > 12) {
        this.changeFontSize(this.fontSize - 2);
      }
    },
    changeFontSize(newSize) {
      // フォントサイズ変更前に読んでいた位置の文字を記録し、変更後に同じ位置へスクロールし直す
      this.holdReadingAnchor(this.captureReadingAnchor(), 300);
      this.fontSize = newSize;
    },
    holdReadingAnchor(anchor, duration) {
      // 指定時間はスクロールによる読書位置の更新を止め、レイアウト変更後に anchor の位置へ戻す
      if (!anchor) return;
      this.readingPosition.anchor = anchor;
      this.readingPosition.holdUntil = Date.now() + duration;
      this.$nextTick(() => this.restoreReadingAnchor(anchor));
    },
    onWrapperScroll() {
      // スクロールが落ち着いたら読んでいる位置を記録する
      clearTimeout(this.readingPosition.scrollTimer);
      this.readingPosition.scrollTimer = setTimeout(() => {
        const remaining = this.readingPosition.holdUntil - Date.now();
        if (remaining > 0) {
          // 位置の保持中にスクロールした場合は、保持期間の終了後に記録し直す
          this.readingPosition.scrollTimer = setTimeout(() => this.onWrapperScroll(), remaining);
          return;
        }
        this.readingPosition.anchor = this.captureReadingAnchor();
      }, 200);
    },
    getCaretAt(x, y) {
      if (document.caretPositionFromPoint) {
        const pos = document.caretPositionFromPoint(x, y);
        return pos && { node: pos.offsetNode, offset: pos.offset };
      }
      if (document.caretRangeFromPoint) {
        const range = document.caretRangeFromPoint(x, y);
        return range && { node: range.startContainer, offset: range.startOffset };
      }
      return null;
    },
    getCharRect(node, offset) {
      const range = document.createRange();
      const start = Math.min(offset, Math.max(node.length - 1, 0));
      range.setStart(node, start);
      range.setEnd(node, Math.min(start + 1, node.length));
      return range.getBoundingClientRect();
    },
    captureReadingAnchor() {
      const text = this.$refs.verticalText;
      if (!text) return null;
      const wrapper = text.parentElement;
      const wrapperRect = wrapper.getBoundingClientRect();
      // 縦書きなので表示領域の右上（最初に読む行の先頭付近）から左へ向かって文字を探す
      const y = Math.max(wrapperRect.top, text.getBoundingClientRect().top) + 40 + this.fontSize;
      const step = Math.max(this.fontSize / 2, 4);
      for (let x = wrapperRect.right - 1; x > wrapperRect.left + wrapperRect.width / 2; x -= step) {
        const caret = this.getCaretAt(x, y);
        if (caret && caret.node.nodeType === Node.TEXT_NODE && text.contains(caret.node)) {
          const charRect = this.getCharRect(caret.node, caret.offset);
          return { ...caret, distanceFromRight: wrapperRect.right - charRect.right };
        }
      }
      return null;
    },
    restoreReadingAnchor(anchor) {
      const text = this.$refs.verticalText;
      if (!text || !text.contains(anchor.node)) return;
      const wrapper = text.parentElement;
      const wrapperRect = wrapper.getBoundingClientRect();
      const charRect = this.getCharRect(anchor.node, anchor.offset);
      // 文字の右端が変更前と同じ位置に来るようにスクロールする
      const delta = charRect.right - (wrapperRect.right - anchor.distanceFromRight);
      wrapper.scrollBy({ left: delta, behavior: 'auto' });
    }
  },
  watch: {
    taskId: {
      handler() {
        this.fetchResult().then(() => {
          this.$nextTick(() => {
            this.setupFootnoteEvents();
            this.setupKeyboardNavigation();
            this.scrollToStart();
          });
        });
      },
      immediate: false
    },
    formattedText: {
      handler() {
        this.$nextTick(() => {
          this.setupFootnoteEvents();
          this.scrollToStart();
        });
      },
      immediate: false
    }
  }
};
</script>

<style scoped>
.read-result-container {
  max-width: 100%;
  padding: 20px;
}

.text-display-container {
  position: relative;
  display: flex;
  align-items: center;
}

.vertical-text-container {
  background: linear-gradient(180deg, #fafafa 0%, #f5f5f5 100%);
  border: 1px solid #e0e0e0;
  border-radius: 8px;
  min-height: 60vh;
  flex: 1;
  margin: 0 5px; /* 10px から 5px に変更 */
}

.nav-button {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  z-index: 10;
  background-color: rgba(255, 255, 255, 0.3) !important;
  transition: all 0.3s ease;
}

.nav-button:hover {
  background-color: rgba(255, 255, 255, 0.8) !important;
  transform: translateY(-50%) scale(1.1);
}

.nav-button-prev {
  left: -5px;
}

.nav-button-next {
  right: -5px;
}

.vertical-text-wrapper {
  overflow-x: auto;
  overflow-y: hidden;
  min-height: 50vh;
  max-height: 70vh;
  width: 100%;
  display: flex;
  justify-content: flex-start;
  align-items: stretch;
}

.vertical-text {
  writing-mode: vertical-rl;
  text-orientation: mixed;
  font-size: 18px;
  line-height: 1.8;
  padding: 40px 20px;
  height: 100%;
  white-space: normal;
  text-combine-upright: digits; /* 数字を縦中横に */
  color: #333;
  text-align: justify;
  width: auto;
  min-width: fit-content;
  overflow-wrap: break-word;
  word-break: break-all;
  font-family: "Noto Serif JP", serif;
}

.vertical-text :deep(.footnote-ref) {
  font-size: 12px;
  color: #1976d2;
  vertical-align: super;
  margin-left: 2px;
  text-combine-upright: digits; /* 数字を縦中横に */  
  cursor: pointer;
  text-decoration: underline;
  transition: color 0.2s ease;
}

.vertical-text :deep(.footnote-ref:hover) {
  color: #0d47a1;
  background-color: rgba(25, 118, 210, 0.1);
  border-radius: 2px;
  padding: 1px 2px;
}

.vertical-text :deep(.tcy) {
  text-combine-upright: all;
  -webkit-text-combine: horizontal;
  -ms-text-combine-horizontal: all;
}

.footnote-tooltip {
  z-index: 9999;
}

.footnote-tooltip :deep(.v-overlay__content) {
  background-color: rgba(33, 33, 33, 0.95) !important;
  color: white !important;
  border-radius: 6px !important;
  padding: 12px 16px !important;
  font-size: 14px !important;
  line-height: 1.5 !important;
  white-space: pre-wrap !important;
  max-width: 400px !important;
  word-wrap: break-word !important;
}

/* 全画面モード */
.text-display-container.is-fullscreen {
  position: fixed;
  inset: 0;
  z-index: 2000;
  width: 100vw;
  max-width: none;
  height: 100vh;
  height: 100dvh;
  padding: 0;
  background: #f5f5f5;
}

.is-fullscreen .vertical-text-container {
  height: 100%;
  min-height: 0;
  margin: 0;
  border: none;
  border-radius: 0;
  box-shadow: none;
  display: flex;
  flex-direction: column;
}

.is-fullscreen .vertical-text-card-text {
  flex: 1;
  min-height: 0;
  display: flex;
}

.is-fullscreen .vertical-text-wrapper {
  height: 100%;
  min-height: 0;
  max-height: none;
}

/* 全画面ではページ送りボタンを本文に重ねて表示し、本文の幅を確保する */
.is-fullscreen .nav-button {
  position: absolute;
  margin: 0;
}

.is-fullscreen .nav-button-prev {
  left: 4px;
}

.is-fullscreen .nav-button-next {
  right: 4px;
}

.fullscreen-exit-button {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 11;
  opacity: 0.6;
}

.fullscreen-exit-button:hover {
  opacity: 1;
}

/* モバイル対応 */
@media (max-width: 768px) {
  .vertical-text {
    font-size: 16px;
    line-height: 2.0;
    padding: 20px 15px;
  }
  
  .read-result-container {
    padding: 10px;
  }
  
  .vertical-text-wrapper {
    min-height: 40vh;
    max-height: 60vh;
  }
  
  .vertical-text-container {
    margin: 0 5px;
  }
  
  .nav-button {
    position: relative;
    margin: 0 5px;
  }
  
  .nav-button-prev {
    left: 0;
  }
  
  .nav-button-next {
    right: 0;
  }
  
  .footnote-tooltip :deep(.v-overlay__content) {
    max-width: 300px !important;
    font-size: 13px !important;
  }
}

/* 印刷対応 */
@media print {
  .v-btn {
    display: none !important;
  }
  
  .vertical-text-container {
    box-shadow: none;
    border: 1px solid #ccc;
  }
  
  .vertical-text {
    font-size: 16px;
    color: #000;
  }
}
</style>