import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

api.interceptors.request.use(config => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  res => res,
  err => {
    if (err.response?.status === 401) {
      localStorage.removeItem('token')
      window.location.hash = '#/login'
    }
    return Promise.reject(err)
  }
)

export default {
  login: (data) => api.post('/auth/login', data),

  getStats: () => api.get('/dashboard/stats'),
  getFraudByProduct: () => api.get('/dashboard/fraud-by-product'),
  getRatingDistribution: (pid) => api.get('/dashboard/rating-distribution', { params: { product_id: pid } }),
  getRiskDistribution: () => api.get('/dashboard/risk-distribution'),
  getFraudTrend: () => api.get('/dashboard/fraud-trend'),

  getReviews: (params) => api.get('/reviews/', { params }),
  getReview: (id) => api.get(`/reviews/${id}`),
  deleteReviews: (ids) => api.post('/reviews/delete', { ids }),

  uploadCsv: (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return api.post('/detection/upload-csv', fd, { headers: { 'Content-Type': 'multipart/form-data' } })
  },
  simulateNext: () => api.post('/detection/simulate-next'),
  simulateReset: () => api.post('/detection/simulate-reset'),
  runOffline: (data) => api.post('/detection/run-offline', data),
  getTasks: () => api.get('/detection/tasks'),
  getDetectionStats: () => api.get('/detection/stats'),

  getAlerts: () => api.get('/alerts/'),
  getUnreadCount: () => api.get('/alerts/unread-count'),
  markRead: (id) => api.put(`/alerts/${id}/read`),
  deleteAlerts: (ids) => api.post('/alerts/delete', { ids }),

  getProfile: () => api.get('/profile/'),
  updateProfile: (data) => api.put('/profile/', data),
  changePassword: (data) => api.put('/profile/password', data),
}
