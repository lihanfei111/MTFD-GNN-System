<template>
  <div style="max-width: 520px">
    <el-card shadow="hover">
      <template #header><span style="font-weight: bold">个人中心</span></template>

      <!-- 展示模式 -->
      <div v-if="!editing">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="用户名">{{ profile.username }}</el-descriptions-item>
          <el-descriptions-item label="邮箱">
            {{ profile.email || '未设置' }}
          </el-descriptions-item>
        </el-descriptions>
        <div style="margin-top: 20px; display: flex; gap: 10px">
          <el-button type="primary" @click="startEdit">修改信息</el-button>
          <el-button @click="showPwDialog = true">修改密码</el-button>
        </div>
      </div>

      <!-- 编辑模式 -->
      <div v-else>
        <el-form :model="form" label-width="70px">
          <el-form-item label="用户名">
            <el-input :model-value="profile.username" disabled />
          </el-form-item>
          <el-form-item label="邮箱">
            <el-input v-model="form.email" placeholder="请输入邮箱" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="saveProfile">保存</el-button>
            <el-button @click="editing = false">取消</el-button>
          </el-form-item>
        </el-form>
      </div>
    </el-card>

    <!-- 修改密码弹窗 -->
    <el-dialog v-model="showPwDialog" title="修改密码" width="400px">
      <el-form :model="pwForm" label-width="80px">
        <el-form-item label="原密码">
          <el-input v-model="pwForm.old_password" type="password" show-password />
        </el-form-item>
        <el-form-item label="新密码">
          <el-input v-model="pwForm.new_password" type="password" show-password />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showPwDialog = false">取消</el-button>
        <el-button type="primary" @click="changePassword">确认修改</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api'

const profile = ref({ username: '', email: '' })
const form = ref({ email: '' })
const editing = ref(false)
const showPwDialog = ref(false)
const pwForm = ref({ old_password: '', new_password: '' })

onMounted(async () => {
  const res = await api.getProfile()
  profile.value = res.data
})

function startEdit() {
  form.value.email = profile.value.email
  editing.value = true
}

async function saveProfile() {
  await api.updateProfile({ email: form.value.email })
  profile.value.email = form.value.email
  editing.value = false
  ElMessage.success('修改成功')
}

async function changePassword() {
  if (!pwForm.value.old_password || !pwForm.value.new_password) {
    ElMessage.warning('请填写完整')
    return
  }
  try {
    await api.changePassword(pwForm.value)
    ElMessage.success('密码修改成功')
    showPwDialog.value = false
    pwForm.value = { old_password: '', new_password: '' }
  } catch (e) {
    ElMessage.error(e.response?.data?.msg || '修改失败')
  }
}
</script>
