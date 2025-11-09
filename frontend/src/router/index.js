import { createRouter, createWebHistory } from 'vue-router'

import App from '../App.vue'
import TaskQueue from '../components/TaskQueue.vue'
import ReadResult from '../components/ReadResult.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      component: TaskQueue,
    },
    {
      path: '/queue',
      name: 'Queue',
      component: TaskQueue,
      props: true
    },
    {
      path: '/read/:taskId',
      name: 'ReadResult',
      component: ReadResult,
      props: true
    }

  ]
})