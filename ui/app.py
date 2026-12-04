# import os
# import streamlit as st
# import requests
# import time
# import uuid
# import logfire
# from dotenv import load_dotenv


# # Load environment variables explicitly from the root directory
# env_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env"))
# load_dotenv(dotenv_path=env_path)


# # Initialize Logfire
# try:
#     token = os.getenv("LOGFIRE_TOKEN")
#     if not token:
#         print("ERROR: LOGFIRE_TOKEN is empty or None!")
#     logfire.configure(token=token)
#     # logfire.instrument_requests() # Disabled due to OpenTelemetry bug on Windows: MeterProvider.get_meter() got multiple values for argument 'version'
#     LOGFIRE_STATUS = "Connected & Tracing"
# except Exception as e:
#     print(f"Logfire Init Error in UI: {e}")
#     LOGFIRE_STATUS = f"Standby (Error: {e})"
    


# # --- PAGE CONFIG ---
# st.set_page_config(
#     page_title="Enterprise Agentic RAG",
#     page_icon="🤖",
#     layout="wide",
# )

# # --- AVATARS ---
# AI_AVATAR = "🤖"
# USER_AVATAR = "👤"


# # --- SESSION MANAGEMENT ---
# if "session_id" not in st.session_state:
#     st.session_state.session_id = str(uuid.uuid4())
#     logfire.info(f"✨ New User Session Created: {st.session_state.session_id}")

# if "messages" not in st.session_state:
#     st.session_state.messages = []


# # --- SIDEBAR ---
# with st.sidebar:
#     st.title("🧠 Agent OS")
#     st.markdown("---")
#     st.success(f"Logfire: {LOGFIRE_STATUS}")
#     st.info(f"Memory ID: {st.session_state.session_id[:8]}")
    
#     if st.button("🗑️ Clear History & Memory", width="stretch", type="primary"):
#         logfire.warn(f"🗑️ Memory Wipe Triggered for session: {st.session_state.session_id}")
#         st.session_state.messages = []
#         st.session_state.session_id = str(uuid.uuid4())
#         st.rerun()

# # --- MAIN CHAT ---
# st.title("🤖 Enterprise Agentic Assistant")


# # Display history
# for message in st.session_state.messages:
#     avatar = AI_AVATAR if message["role"] == "assistant" else USER_AVATAR
#     with st.chat_message(message["role"], avatar=avatar):
#         st.markdown(message["content"])

# # Chat Input
# if prompt := st.chat_input("Ask about your documentation..."):
#     # START TRACE: User Interaction
#     with logfire.span("💬 User Chat Interaction", user_query=prompt, session_id=st.session_state.session_id):
        
#         st.session_state.messages.append({"role": "user", "content": prompt})
#         with st.chat_message("user", avatar=USER_AVATAR):
#             st.markdown(prompt)

#         # Assistant Response
#         with st.chat_message("assistant", avatar=AI_AVATAR):
#             with st.status("🔍 Agent is thinking...", expanded=True) as status:
#                 try:
#                     # DISTRIBUTED TRACE: Calling Backend
#                     with logfire.span("📡 Calling RAG Backend"):
#                         # Get backend URL from env, or default to local if not set
#                         base_url = os.getenv("BACKEND_URL", "http://localhost:8000")
#                         url = f"{base_url}/query"
#                         payload = {"q": prompt, "thread_id": st.session_state.session_id}
#                         response = requests.post(url, json=payload, timeout=60)
#                         data = response.json()
                    
#                     # Show Reasoning Steps from Backend
#                     steps = data.get("thought_process", [])
#                     for step in steps:
#                         st.write(f"⚙️ {step}")
                    
#                     status.update(label="✅ Answer Synthesized", state="complete", expanded=False)
                    
#                     # --- SHOW SOURCES (NESTED EXPANDABLES) ---
#                     sources = data.get("sources", [])
#                     if sources:
#                         with st.expander("📄 View Retrieved Context (Sources)"):
#                             for i, source in enumerate(sources):
#                                 # Create a preview title for each chunk
#                                 preview = source[:100].replace("\n", " ") + "..."
#                                 with st.expander(f"Chunk {i+1}: {preview}"):
#                                     st.info(source)
#                 except Exception as e:
#                     logfire.error(f"❌ UI-Backend Connection Failed: {e}")
#                     status.update(label="❌ Connection Failed", state="error")
#                     st.error("Backend Offline.")
#                     st.stop()

#             # Final Answer Streaming
#             answer_placeholder = st.empty()
#             full_answer = data.get("answer", "No response.")
            
#             curr_text = ""
#             for char in full_answer:
#                 curr_text += char
#                 answer_placeholder.markdown(curr_text + "▌")
#                 time.sleep(0.005)
            
#             answer_placeholder.markdown(full_answer)
#             st.session_state.messages.append({"role": "assistant", "content": full_answer})
#             logfire.info("✅ Chat cycle completed successfully.")











import os
import streamlit as st
import requests
import time
import uuid
import logging

from dotenv import load_dotenv


# ==========================================
# ENVIRONMENT CONFIGURATION
# ==========================================

env_path = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", ".env")
)
load_dotenv(dotenv_path=env_path)


# ==========================================
# LOGGING CONFIGURATION
# ==========================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger(__name__)


# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="Enterprise Agentic RAG",
    page_icon="🤖",
    layout="wide",
)


# ==========================================
# AVATARS
# ==========================================

AI_AVATAR = "🤖"
USER_AVATAR = "👤"


# ==========================================
# SESSION MANAGEMENT
# ==========================================

if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())

    logger.info(
        "New user session created: %s",
        st.session_state.session_id
    )

if "messages" not in st.session_state:
    st.session_state.messages = []


# ==========================================
# SIDEBAR
# ==========================================

with st.sidebar:

    st.title("🧠 Agent OS")
    st.markdown("---")

    st.success("Logging: Active")

    st.info(
        f"Memory ID: {st.session_state.session_id[:8]}"
    )

    if st.button(
        "🗑️ Clear History & Memory",
        width="stretch",
        type="primary"
    ):

        logger.info(
            "Memory wipe triggered for session: %s",
            st.session_state.session_id
        )

        st.session_state.messages = []
        st.session_state.session_id = str(uuid.uuid4())

        st.rerun()


# ==========================================
# MAIN CHAT
# ==========================================

st.title("🤖 Enterprise Agentic Assistant")


# ==========================================
# DISPLAY CHAT HISTORY
# ==========================================

for message in st.session_state.messages:

    avatar = (
        AI_AVATAR
        if message["role"] == "assistant"
        else USER_AVATAR
    )

    with st.chat_message(
        message["role"],
        avatar=avatar
    ):
        st.markdown(message["content"])


# ==========================================
# CHAT INPUT
# ==========================================

if prompt := st.chat_input(
    "Ask about your documentation..."
):

    logger.info(
        "User query received | Session: %s",
        st.session_state.session_id
    )

    st.session_state.messages.append(
        {
            "role": "user",
            "content": prompt
        }
    )

    with st.chat_message(
        "user",
        avatar=USER_AVATAR
    ):
        st.markdown(prompt)


    # ==========================================
    # ASSISTANT RESPONSE
    # ==========================================

    with st.chat_message(
        "assistant",
        avatar=AI_AVATAR
    ):

        with st.status(
            "🔍 Agent is thinking...",
            expanded=True
        ) as status:

            try:

                # ==========================================
                # BACKEND API REQUEST
                # ==========================================

                base_url = os.getenv(
                    "BACKEND_URL",
                    "http://localhost:8000"
                ).rstrip("/")

                url = f"{base_url}/query"

                payload = {
                    "q": prompt,
                    "thread_id": st.session_state.session_id
                }

                logger.info("Sending query to backend: %s", url)

                start_time = time.time()

                response = requests.post(
                    url,
                    json=payload,
                    timeout=120
                )

                response.raise_for_status()

                data = response.json()

                elapsed_time = time.time() - start_time

                logger.info(
                    "Backend response received in %.2f seconds",
                    elapsed_time
                )


                # ==========================================
                # DISPLAY REASONING STEPS
                # ==========================================

                steps = data.get(
                    "thought_process",
                    []
                )

                for step in steps:
                    st.write(f"⚙️ {step}")


                status.update(
                    label="✅ Answer Synthesized",
                    state="complete",
                    expanded=False
                )


                # ==========================================
                # DISPLAY SOURCES
                # ==========================================

                sources = data.get(
                    "sources",
                    []
                )

                if sources:

                    with st.expander(
                        "📄 View Retrieved Context (Sources)"
                    ):

                        for i, source in enumerate(sources):

                            preview = (
                                source[:100]
                                .replace("\n", " ")
                                + "..."
                            )

                            with st.expander(
                                f"Chunk {i + 1}: {preview}"
                            ):
                                st.info(source)


            except requests.exceptions.Timeout:

                logger.error(
                    "Backend request timed out."
                )

                status.update(
                    label="❌ Request Timed Out",
                    state="error"
                )

                st.error(
                    "The backend took too long to respond. "
                    "Check your FastAPI terminal logs."
                )

                st.stop()


            except requests.exceptions.RequestException as e:

                logger.exception(
                    "Backend API request failed."
                )

                status.update(
                    label="❌ Backend Connection Failed",
                    state="error"
                )

                st.error(
                    f"Backend request failed: {e}"
                )

                st.stop()


            except Exception as e:

                logger.exception(
                    "Unexpected error during chat interaction."
                )

                status.update(
                    label="❌ Unexpected Error",
                    state="error"
                )

                st.error(
                    f"An unexpected error occurred: {e}"
                )

                st.stop()


        # ==========================================
        # STREAM FINAL ANSWER
        # ==========================================

        answer_placeholder = st.empty()

        full_answer = data.get(
            "answer",
            "No response."
        )

        curr_text = ""

        for char in full_answer:

            curr_text += char

            answer_placeholder.markdown(
                curr_text + "▌"
            )

            time.sleep(0.005)

        answer_placeholder.markdown(
            full_answer
        )


        # ==========================================
        # SAVE ASSISTANT RESPONSE
        # ==========================================

        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": full_answer
            }
        )

        logger.info(
            "Chat cycle completed successfully."
        )

