import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import ShelterHandlingView from '@/views/ShelterHandlingView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/shelter_handling', name: 'shelter-handling', component: ShelterHandlingView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
