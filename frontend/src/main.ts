import { createApp } from 'vue';
import App from './App.vue';
import { createVuetify } from 'vuetify';
import 'vuetify/styles';
import '@mdi/font/css/materialdesignicons.css';
import { createPinia } from 'pinia';
import router from './router/index';

const vuetify = createVuetify();

createApp(App)
  .use(vuetify)
  .use(createPinia())
  .use(router)
  .mount('#app');
