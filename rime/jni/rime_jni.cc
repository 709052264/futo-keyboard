#include <jni.h>
#include <rime_api.h>
#include <string>
#include <vector>

// 静态链接时必须显式引用插件模块，否则会被链接器丢弃
extern void rime_require_module_lua();
extern void rime_require_module_octagram();

static RimeSessionId session = 0;
static const char* modules[] = {"default", "lua", "octagram", nullptr};
static std::string shared_dir, user_dir, app_name;

static RimeApi* api() { return rime_get_api(); }

static std::string str(JNIEnv* env, jstring s) {
  const char* c = env->GetStringUTFChars(s, nullptr);
  std::string out(c);
  env->ReleaseStringUTFChars(s, c);
  return out;
}

// 返回 UTF-8 字节数组：NewStringUTF 遇到 emoji 会崩溃
static jobjectArray pack(JNIEnv* env, const std::vector<std::string>& v) {
  jclass bytes = env->FindClass("[B");
  jobjectArray arr = env->NewObjectArray(v.size(), bytes, nullptr);
  for (size_t i = 0; i < v.size(); ++i) {
    jbyteArray b = env->NewByteArray(v[i].size());
    env->SetByteArrayRegion(b, 0, v[i].size(), reinterpret_cast<const jbyte*>(v[i].data()));
    env->SetObjectArrayElement(arr, i, b);
    env->DeleteLocalRef(b);
  }
  return arr;
}

static bool alive() {
  if (!session || !api()->find_session(session)) session = api()->create_session();
  return session != 0;
}

#define JNI(ret, name) extern "C" JNIEXPORT ret JNICALL Java_icu_astronot233_rime_Rime_##name

JNI(void, nativeStart)(JNIEnv* env, jobject, jstring shared, jstring user, jstring app, jboolean full) {
  shared_dir = str(env, shared);
  user_dir = str(env, user);
  app_name = "rime." + str(env, app);
  RIME_STRUCT(RimeTraits, traits);
  traits.shared_data_dir = shared_dir.c_str();
  traits.user_data_dir = user_dir.c_str();
  traits.app_name = app_name.c_str();
  traits.distribution_name = "FUTO Keyboard";
  traits.distribution_code_name = "futo";
  traits.distribution_version = "1";
  traits.modules = modules;
  static bool setup_done = false;
  if (!setup_done) {
    rime_require_module_lua();
    rime_require_module_octagram();
    api()->setup(&traits);
    setup_done = true;
  }
  api()->initialize(&traits);
  if (api()->start_maintenance(full)) api()->join_maintenance_thread();
}

JNI(void, nativeStop)(JNIEnv*, jobject) {
  if (session) api()->destroy_session(session);
  session = 0;
  api()->finalize();
}

JNI(jboolean, nativeKey)(JNIEnv*, jobject, jint code, jint mask) {
  return alive() && api()->process_key(session, code, mask);
}

JNI(void, nativeCommit)(JNIEnv*, jobject) { if (alive()) api()->commit_composition(session); }
JNI(void, nativeClear)(JNIEnv*, jobject) { if (alive()) api()->clear_composition(session); }

JNI(void, nativeSimulate)(JNIEnv* env, jobject, jstring keys) {
  if (alive()) api()->simulate_key_sequence(session, str(env, keys).c_str());
}

JNI(jboolean, nativeSelect)(JNIEnv*, jobject, jint index) {
  return alive() && api()->select_candidate(session, index);
}

JNI(jboolean, nativeSelectSchema)(JNIEnv* env, jobject, jstring id) {
  return alive() && api()->select_schema(session, str(env, id).c_str());
}

JNI(void, nativeSetOption)(JNIEnv* env, jobject, jstring name, jboolean value) {
  if (alive()) api()->set_option(session, str(env, name).c_str(), value);
}

JNI(jobjectArray, nativeSchemata)(JNIEnv* env, jobject) {
  std::vector<std::string> out;
  RimeSchemaList list = {0, nullptr};
  if (api()->get_schema_list(&list)) {
    for (size_t i = 0; i < list.size; ++i) {
      out.push_back(list.list[i].schema_id);
      out.push_back(list.list[i].name);
    }
    api()->free_schema_list(&list);
  }
  return pack(env, out);
}

// [上屏文字, 预编辑, 候选1, 注释1, ...]
JNI(jobjectArray, nativeState)(JNIEnv* env, jobject) {
  std::vector<std::string> out(2);
  if (!alive()) return pack(env, out);
  RIME_STRUCT(RimeCommit, commit);
  if (api()->get_commit(session, &commit)) {
    if (commit.text) out[0] = commit.text;
    api()->free_commit(&commit);
  }
  RIME_STRUCT(RimeContext, context);
  if (api()->get_context(session, &context)) {
    if (context.composition.preedit) out[1] = context.composition.preedit;
    api()->free_context(&context);
  }
  RimeCandidateListIterator it = {0};
  if (api()->candidate_list_begin(session, &it)) {
    for (int n = 0; n < 100 && api()->candidate_list_next(&it); ++n) {
      out.push_back(it.candidate.text ? it.candidate.text : "");
      out.push_back(it.candidate.comment ? it.candidate.comment : "");
    }
    api()->candidate_list_end(&it);
  }
  return pack(env, out);
}
