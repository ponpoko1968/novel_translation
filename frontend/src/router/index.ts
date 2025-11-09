import { createRouter, createWebHistory, RouteRecordRaw } from 'vue-router'

import TaskQueue from '../components/TaskQueue.vue'
import ReadResult from '../components/ReadResult.vue'

const routes: RouteRecordRaw[] = [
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

export default createRouter({
  history: createWebHistory(),
  routes
})