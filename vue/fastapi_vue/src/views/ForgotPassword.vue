<template>
  <div class="forgot-page">
    <van-nav-bar
      title="找回密码"
      left-arrow
      @click-left="onClickLeft"
      fixed
    />

    <div class="forgot-container">
      <div class="forgot-header">
        <h2>邮箱验证</h2>
        <p>使用 QQ 邮箱验证码登录，或重置密码</p>
      </div>

      <div class="mode-switch">
        <van-button
          size="small"
          :type="mode === 'login' ? 'primary' : 'default'"
          @click="mode = 'login'"
        >
          验证码登录
        </van-button>
        <van-button
          size="small"
          :type="mode === 'reset' ? 'primary' : 'default'"
          @click="mode = 'reset'"
        >
          重置密码
        </van-button>
      </div>

      <van-form @submit="onSubmit" class="forgot-form">
        <van-cell-group inset>
          <van-field
            v-model="email"
            name="email"
            label="QQ邮箱"
            placeholder="请输入 QQ 邮箱"
            :rules="[
              { required: true, message: '请填写 QQ 邮箱' },
              { validator: validateEmail, message: '只支持 @qq.com / @foxmail.com' }
            ]"
          />
          <van-field
            v-model="code"
            name="code"
            label="验证码"
            placeholder="请输入 6 位验证码"
            maxlength="6"
            :rules="[
              { required: true, message: '请填写验证码' },
              { validator: (v) => /^\d{6}$/.test(v), message: '验证码为 6 位数字' }
            ]"
          >
            <template #button>
              <van-button
                size="small"
                type="primary"
                :disabled="countdown > 0 || sending"
                @click="onSendCode"
              >
                {{ countdown > 0 ? `${countdown}s` : '获取验证码' }}
              </van-button>
            </template>
          </van-field>
          <van-field
            v-if="mode === 'reset'"
            v-model="newPassword"
            type="password"
            name="newPassword"
            label="新密码"
            placeholder="请输入新密码（至少 8 位）"
            :rules="[
              { required: true, message: '请填写新密码' },
              { validator: (v) => v.length >= 8 && v.length <= 64, message: '密码需 8-64 个字符' }
            ]"
          />
          <van-field
            v-if="mode === 'reset'"
            v-model="confirmPassword"
            type="password"
            name="confirmPassword"
            label="确认密码"
            placeholder="请再次输入新密码"
            :rules="[
              { required: true, message: '请确认新密码' },
              { validator: validatePassword, message: '两次密码不一致' }
            ]"
          />
        </van-cell-group>

        <div class="submit-btn">
          <van-button round block type="primary" native-type="submit" size="large">
            {{ mode === 'login' ? '验证码登录' : '重置密码' }}
          </van-button>
        </div>

        <div class="login-link">
          <span @click="goToLogin">返回密码登录</span>
        </div>
      </van-form>
    </div>
  </div>
</template>

<script setup>
import { ref, onUnmounted } from 'vue';
import { useRouter } from 'vue-router';
import { showToast } from 'vant';
import { useUserStore } from '../store/user';

const router = useRouter();
const userStore = useUserStore();

const mode = ref('login');
const email = ref('');
const code = ref('');
const newPassword = ref('');
const confirmPassword = ref('');
const countdown = ref(0);
const sending = ref(false);
let timer = null;

const validateEmail = (value) => /^[^@\s]+@(qq|foxmail)\.com$/i.test(value);
const validatePassword = () => newPassword.value === confirmPassword.value;

const startCountdown = () => {
  countdown.value = 60;
  timer = setInterval(() => {
    countdown.value -= 1;
    if (countdown.value <= 0) {
      clearInterval(timer);
      timer = null;
    }
  }, 1000);
};

const onSendCode = async () => {
  if (!validateEmail(email.value) || sending.value || countdown.value > 0) {
    if (!validateEmail(email.value)) {
      showToast('请输入 QQ 邮箱');
    }
    return;
  }

  sending.value = true;
  try {
    const result = await userStore.sendCode(email.value.trim(), mode.value);
    if (result.success) {
      showToast(result.message);
      startCountdown();
    } else {
      showToast({ type: 'fail', message: result.message });
    }
  } finally {
    sending.value = false;
  }
};

const onSubmit = async () => {
  const tip = mode.value === 'login' ? '登录中...' : '重置中...';
  showToast({
    type: 'loading',
    message: tip,
    forbidClick: true,
    duration: 0
  });

  try {
    if (mode.value === 'login') {
      const result = await userStore.loginByCode(email.value.trim(), code.value.trim());
      if (result.success) {
        showToast({ type: 'success', message: result.message });
        router.push('/');
      } else {
        showToast({ type: 'fail', message: result.message });
      }
      return;
    }

    const result = await userStore.resetPassword(
      email.value.trim(),
      code.value.trim(),
      newPassword.value
    );
    if (result.success) {
      showToast({ type: 'success', message: result.message });
      router.replace('/login');
    } else {
      showToast({ type: 'fail', message: result.message });
    }
  } catch (error) {
    showToast({ type: 'fail', message: '操作失败，请稍后再试' });
  }
};

const onClickLeft = () => {
  router.back();
};

const goToLogin = () => {
  router.replace('/login');
};

onUnmounted(() => {
  if (timer) clearInterval(timer);
});
</script>

<style scoped>
.forgot-page {
  min-height: 100vh;
  background-color: #f7f8fa;
}

.forgot-container {
  padding-top: 56px;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.forgot-header {
  text-align: center;
  margin: 40px 0 20px;
}

.forgot-header h2 {
  color: #323233;
  font-size: 22px;
}

.forgot-header p {
  margin-top: 10px;
  color: #969799;
  font-size: 14px;
}

.mode-switch {
  display: flex;
  gap: 10px;
  margin-bottom: 16px;
}

.forgot-form {
  width: 100%;
  padding: 0 16px;
}

.submit-btn {
  margin: 24px 16px;
}

.login-link {
  text-align: center;
  margin-top: 16px;
  color: #1989fa;
  font-size: 14px;
  cursor: pointer;
}
</style>
