import { createRouter, createWebHistory, RouteRecordRaw } from 'vue-router'

import TaskQueue from '../components/TaskQueue.vue'
import ReadResult from '../components/ReadResult.vue'

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    component: TaskQueue,
    meta: { title: 'タスク一覧' }
  },
  {
    path: '/queue',
    name: 'Queue',
    component: TaskQueue,
    props: true,
    meta: { title: 'タスク一覧' }
  },
  {
    path: '/read/:taskId',
    name: 'ReadResult',
    component: ReadResult,
    props: true,
    meta: { title: '閲覧' }
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.afterEach((to) => {
  document.title = (to.meta.title as string) || 'タスク一覧'
})

export default router