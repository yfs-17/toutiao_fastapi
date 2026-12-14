<template>
  <div class="register-page">
    <van-nav-bar
      title="用户注册"
      left-arrow
      @click-left="onClickLeft"
      fixed
    />

    <div class="register-container">
      <div class="register-logo">
        <van-image
          width="80"
          height="80"
          src="https://fastly.jsdelivr.net/npm/@vant/assets/cat.jpeg"
          round
        />
        <h2>新闻资讯</h2>
      </div>

      <van-form @submit="onSubmit" class="register-form">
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
            v-model="password"
            type="password"
            name="password"
            label="密码"
            placeholder="请输入密码（至少 8 位）"
            :rules="[
              { required: true, message: '请填写密码' },
              { validator: (v) => v.length >= 8 && v.length <= 64, message: '密码需 8-64 个字符' }
            ]"
          />
          <van-field
            v-model="confirmPassword"
            type="password"
            name="confirmPassword"
            label="确认密码"
            placeholder="请再次输入密码"
            :rules="[
              { required: true, message: '请确认密码' },
              { validator: validatePassword, message: '两次密码不一致' }
            ]"
          />
        </van-cell-group>

        <div class="submit-btn">
          <van-button round block type="primary" native-type="submit" size="large">
            注册
          </van-button>
        </div>

        <div class="login-link">
          已有账号？<span @click="goToLogin">去登录</span>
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

const email = ref('');
const code = ref('');
const password = ref('');
const confirmPassword = ref('');
const countdown = ref(0);
const sending = ref(false);
let timer = null;

const validateEmail = (value) => /^[^@\s]+@(qq|foxmail)\.com$/i.test(value);
const validatePassword = () => password.value === confirmPassword.value;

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
    const result = await userStore.sendCode(email.value.trim(), 'register');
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
  showToast({
    type: 'loading',
    message: '注册中...',
    forbidClick: true,
    duration: 0
  });

  try {
    const result = await userStore.register({
      email: email.value.trim(),
      password: password.value,
      code: code.value.trim()
    });

    if (result.success) {
      showToast({ type: 'success', message: result.message });
      router.push('/');
    } else {
      showToast({ type: 'fail', message: result.message });
    }
  } catch (error) {
    showToast({ type: 'fail', message: '注册失败，请稍后再试' });
  }
};

const onClickLeft = () => {
  router.back();
};

const goToLogin = () => {
  router.push('/login');
};

onUnmounted(() => {
  if (timer) clearInterval(timer);
});
</script>

<style scoped>
.register-page {
  min-height: 100vh;
  background-color: #f7f8fa;
}

.register-container {
  padding-top: 56px;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.register-logo {
  margin: 40px 0;
  text-align: center;
}

.register-logo h2 {
  margin-top: 16px;
  color: #323233;
  font-size: 22px;
}

.register-form {
  width: 100%;
  padding: 0 16px;
}

.submit-btn {
  margin: 24px 16px;
}

.login-link {
  text-align: center;
  margin-top: 16px;
  color: #969799;
  font-size: 14px;
}

.login-link span {
  color: #1989fa;
  cursor: pointer;
}
</style>
