for user in "user1 user2"; do
    sudo sh -c "echo 'exec python3 session_env.py' >> /home/$user/.bashrc"
done