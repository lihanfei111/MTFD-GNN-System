from app import create_app

app = create_app()

if __name__ == '__main__':
    print('Flask 后端启动: http://localhost:5000')
    app.run(debug=True, port=5000)
