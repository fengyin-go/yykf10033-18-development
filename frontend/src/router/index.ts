import { createRouter, createWebHistory } from 'vue-router'

import AuditPackView from '@/views/AuditPackView.vue'
import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 固定路径需放在动态的 /:moduleKey 之前，避免 audit-pack 被当成通用模块
    { path: '/audit-pack', name: 'audit-pack', component: AuditPackView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
