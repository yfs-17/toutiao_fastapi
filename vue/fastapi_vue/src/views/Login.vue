<template>
  <div class="login-page">
    <van-nav-bar
      title="用户登录"
      left-arrow
      @click-left="onClickLeft"
      fixed
    />

    <div class="login-container">
      <div class="login-logo">
        <van-image
          width="80"
          height="80"
          src="https://fastly.jsdelivr.net/npm/@vant/assets/cat.jpeg"
          round
        />
        <h2>新闻资讯</h2>
      </div>

      <van-form @submit="onSubmit" class="login-form">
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
            v-model="password"
            type="password"
            name="password"
            label="密码"
            placeholder="请输入密码"
            :rules="[{ required: true, message: '请填写密码' }]"
          />
        </van-cell-group>

        <div class="submit-btn">
          <van-button round block type="primary" native-type="submit" size="large">
            登录
          </van-button>
        </div>

        <div class="login-links">
          <span @click="goToForgot">忘记密码 / 验证码登录</span>
          <span @click="goToRegister">注册账号</span>
        </div>
      </van-form>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { showToast } from 'vant';
import { useUserStore } from '../store/user';

const router = useRouter();
const userStore = useUserStore();

const email = ref('');
const password = ref('');

const validateEmail = (value) => /^[^@\s]+@(qq|foxmail)\.com$/i.test(value);

onMounted(() => {
  // 因登录态失效被重定向过来的，给个明确提示
  if (sessionStorage.getItem('authExpired')) {
    sessionStorage.removeItem('authExpired');
    showToast('登录已过期，请重新登录');
  }
});

const onSubmit = async () => {
  showToast({
    type: 'loading',
    message: '登录中...',
    forbidClick: true,
    duration: 0
  });

  try {
    const result = await userStore.login({
      email: email.value.trim(),
      password: password.value
    });

    if (result.success) {
      showToast({
        type: 'success',
        message: result.message
      });
      router.push('/');
    } else {
      showToast({
        type: 'fail',
        message: result.message
      });
    }
  } catch (error) {
    showToast({
      type: 'fail',
      message: '登录失败，请稍后再试'
    });
  }
};

const onClickLeft = () => {
  router.back();
};

const goToForgot = () => {
  router.push('/forgot-password');
};

const goToRegister = () => {
  router.push('/register');
};
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  background-color: #f7f8fa;
}

.login-container {
  padding-top: 56px;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.login-logo {
  margin: 40px 0;
  text-align: center;
}

.login-logo h2 {
  margin-top: 16px;
  color: #323233;
  font-size: 22px;
}

.login-form {
  width: 100%;
  padding: 0 16px;
}

.submit-btn {
  margin: 24px 16px;
}

.login-links {
  display: flex;
  justify-content: space-between;
  margin: 0 16px;
  color: #969799;
  font-size: 14px;
}

.login-links span {
  color: #1989fa;
  cursor: pointer;
}
</style>
