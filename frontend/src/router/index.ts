import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import TrainingView from '@/views/TrainingView.vue'
import ModelView from '@/views/ModelView.vue'
import AppealView from '@/views/AppealView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 申诉流转专题页：训练样本页与诊断模型页承载新增入口，标注申诉页是统一复核台。
    { path: '/training', name: 'training', component: TrainingView },
    { path: '/model', name: 'model', component: ModelView },
    { path: '/appeal', name: 'appeal', component: AppealView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
