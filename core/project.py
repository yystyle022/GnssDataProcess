import os
import sys
import sqlite3
import time


class projectmanager:
    db_path = os.path.join(os.path.dirname(sys.argv[0]), 'config', 'run.db')
    project_table = "project_history"

    @classmethod
    def get_historys(cls):
        with sqlite3.connect(cls.db_path) as conn:
            cursor = conn.cursor()
            cls.create_table(cursor=cursor)
            cursor.execute("select * from project_history order by last_open desc limit 20")
            data = cursor.fetchall()
            cursor.close()
        return data

    @classmethod
    def create_table(cls, cursor):
        cursor.execute("select name from sqlite_master where type='table'  and name ='project_history'")
        if len(cursor.fetchall()) == 0:
            cursor.execute("""
                            create table main.project_history
                            (   
                                name text,
                                path text,
                                last_open float
                            );
                        """)

    @classmethod
    def insert_history(cls, *, name, path):
        with sqlite3.connect(cls.db_path) as conn:
            cursor = conn.cursor()
            cls.create_table(cursor=cursor)
            if cursor.execute("select * from project_history where path=?", (path,)).fetchone():
                cursor.execute("update project_history set last_open=? where path=?", (time.time(), path,))
            else:
                cursor.execute("insert into project_history(name,path,last_open)values (?,?,?)", (name, path, time.time()))
            cursor.close()

    @classmethod
    def delete_history(cls, *, path):
        """
        从历史记录中删除指定路径
        Args:
        path: 要删除的项目路径
        """
        with sqlite3.connect(cls.db_path) as conn:
            cursor = conn.cursor()
            cls.create_table(cursor=cursor)
            cursor.execute("DELETE FROM project_history WHERE path=?", (path,))
            conn.commit()
            cursor.close()


if __name__ == '__main__':
    print(projectmanager.get_historys())
    for i in range(10):
        projectmanager.insert_history(name=str(i), path=str(i))

    print(projectmanager.get_historys())
