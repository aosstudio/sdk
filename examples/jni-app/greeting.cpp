#include <jni.h>

extern "C" JNIEXPORT jstring JNICALL
Java_demo_jniapp_MainActivity_greeting(JNIEnv *env, jclass) {
  return env->NewStringUTF("Hello from JNI");
}
