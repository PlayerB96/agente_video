import { createRouter, createWebHistory } from 'vue-router'

import DashboardLayout from '@/layouts/DashboardLayout.vue'
import DashboardPage from '@/pages/DashboardPage.vue'
import FlowPage from '@/pages/FlowPage.vue'
import LoginPage from '@/pages/LoginPage.vue'
import RendersPage from '@/pages/RendersPage.vue'
import SettingsPage from '@/pages/SettingsPage.vue'
import SocialPage from '@/pages/SocialPage.vue'
import { useAuthStore } from '@/stores/auth'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: LoginPage,
      meta: { public: true, title: 'Login' },
    },
    {
      path: '/',
      component: DashboardLayout,
      children: [
        {
          path: '',
          name: 'summary',
          component: DashboardPage,
          meta: { title: 'Resumen', subtitle: 'Estado del sistema y motores locales' },
        },
        {
          path: 'flujo',
          name: 'flow',
          component: FlowPage,
          meta: { title: 'Flujo', subtitle: 'Orquestación visual estilo n8n' },
        },
        {
          path: 'renders',
          name: 'renders',
          component: RendersPage,
          meta: { title: 'Renders', subtitle: 'Videos renderizados y su miniatura' },
        },
        {
          path: 'redes',
          name: 'social',
          component: SocialPage,
          meta: { title: 'Redes', subtitle: 'Cuentas vinculadas para publicar' },
        },
        {
          path: 'configuraciones',
          name: 'settings',
          component: SettingsPage,
          meta: { title: 'Configuraciones', subtitle: 'Logo, tipografía, colores y reglas animadas' },
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: { name: 'summary' },
    },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.bootstrapped) {
    await auth.bootstrap()
  }
  if (to.meta.public) {
    if (auth.isAuthenticated && to.name === 'login') {
      return { name: 'summary' }
    }
    return true
  }
  if (!auth.isAuthenticated) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  return true
})
